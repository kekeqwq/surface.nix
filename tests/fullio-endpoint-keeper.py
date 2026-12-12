#!/usr/bin/env python3
"""The keeper can recover after a successful transaction, never an uncertain one."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/fullio-endpoint-keeper.sh'


class Keeper(unittest.TestCase):
    def run_keeper(self, scenario):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            status = root / 'pcm'
            status.write_text('state: RUNNING\ntrigger_time: 100.1\n')
            keeper = root / 'keeper.sh'
            keeper.write_text(SCRIPT.read_text().replace('/proc/asound/card0/pcm0p/sub0/status', str(status)))
            helpers = {
                'python3': '''#!/usr/bin/env bash
set -eu
trigger=$(awk '/^trigger_time:/ { print $2 }' "$FAKE/pcm")
printf '%s\\n' "$trigger" >>"$FAKE/calls"
if [[ $trigger == 100.1 ]]; then
    if [[ $CASE == disappear ]]; then
        printf 'state: SETUP\\n' >"$FAKE/pcm"
    else
        printf 'state: RUNNING\\ntrigger_time: 101.1\\n' >"$FAKE/pcm"
    fi
    [[ $CASE != uncertain ]]
fi
''',
                'sleep': '''#!/usr/bin/env bash
set -eu
n=0; if [[ -f "$FAKE/tick" ]]; then n=$(<"$FAKE/tick"); fi
n=$((n+1)); echo "$n" >"$FAKE/tick"
if [[ $CASE == disappear ]]; then
    # Resuming the same trigger or seeing an older value isn't a safe retry.
    case $n in
        3) printf 'state: RUNNING\\ntrigger_time: 100.1\\n' >"$FAKE/pcm" ;;
        4) printf 'state: RUNNING\\ntrigger_time: 99.1\\n' >"$FAKE/pcm" ;;
        5) printf 'state: RUNNING\\ntrigger_time: 101.1\\n' >"$FAKE/pcm" ;;
    esac
fi
if (( n > 10 )); then kill -TERM "$PPID"; fi
''',
            }
            for name, script in helpers.items():
                f = root / name
                f.write_text(script)
                f.chmod(0o755)
            env = dict(os.environ, PATH=f'{root}:{os.environ["PATH"]}', FAKE=tmp, CASE=scenario)
            cp = subprocess.run(['bash', str(keeper), '/unused/amixer', '/unused/vol', '0'],
                                env=env, text=True, capture_output=True, timeout=5)
            return cp.returncode, (root / 'calls').read_text().splitlines(), cp.stdout, cp.stderr

    def test_successful_transaction_with_new_trigger(self):
        rc, calls, out, err = self.run_keeper('new')
        self.assertEqual(rc, -15)
        self.assertEqual(calls, ['100.1', '101.1'])
        self.assertIn('waiting for a newer trigger without retry', err)
        self.assertIn('Endpoint armed for trigger_time=101.1', out)
        self.assertNotIn('Endpoint armed for trigger_time=100.1', out)

    def test_disappeared_pcm_does_not_replay_old_trigger(self):
        rc, calls, out, _ = self.run_keeper('disappear')
        self.assertEqual(rc, -15)
        self.assertEqual(calls, ['100.1', '101.1'])
        self.assertIn('Endpoint armed for trigger_time=101.1', out)

    def test_failed_transaction_still_stops(self):
        rc, calls, out, err = self.run_keeper('uncertain')
        self.assertEqual(rc, 1)
        self.assertEqual(calls, ['100.1'])
        self.assertIn('stopped without retry', err)
        self.assertNotIn('Endpoint armed', out)

if __name__ == '__main__':
    unittest.main()
