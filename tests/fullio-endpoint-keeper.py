#!/usr/bin/env python3
"""Recovery may wait for a new trigger, but never replay an uncertain write."""
import errno
import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/fullio-endpoint-keeper.sh'
SPEC = importlib.util.spec_from_file_location('volume_once', SCRIPT.with_name('fullio-reference-volume-once.py'))
VOLUME = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VOLUME)


class VolumeHelper(unittest.TestCase):
    def test_only_reserved_errno_on_unmute_is_deferral(self):
        for stage, number, expected in (
            ('unmute', errno.ENODATA, VOLUME.UnmuteNotSubmitted),
            ('unmute', errno.EAGAIN, RuntimeError),
            ('unmute', errno.ETIMEDOUT, RuntimeError),
            ('mute', errno.ENODATA, RuntimeError),
            ('gain/GainStep', errno.ENODATA, RuntimeError),
        ):
            result = subprocess.CompletedProcess([], 1, '', f'tlv_write rc={-number} (reason)  payload=4 bytes\n')
            with self.subTest(stage=stage, errno=number), patch.object(VOLUME.subprocess, 'run', return_value=result):
                with self.assertRaises(expected) as caught:
                    VOLUME.write_tlv(Path('/unused'), 'hw:0', 1, bytes(4), False, stage=stage)
                self.assertIs(type(caught.exception), expected)

    def test_main_reports_deferred_unmute_after_gain_ack(self):
        with tempfile.TemporaryDirectory() as tmp:
            writer = Path(tmp) / 'tlv_write'
            writer.touch()
            args = ['volume-once', '--tlv-write', str(writer), '--delta-table', '/unused']
            calls = [
                subprocess.CompletedProcess([], 0, 'tlv_write rc=0 (OK)  payload=224 bytes\n', ''),
                subprocess.CompletedProcess([], 1, f'tlv_write rc={-errno.ENODATA} (reason)  payload=4 bytes\n', ''),
            ]
            with (patch.object(VOLUME.sys, 'argv', args),
                  patch.object(VOLUME, 'load_deltas', return_value=[bytes(216)] * 30),
                  patch.object(VOLUME, 'find_named_control_numid', side_effect=[1, 2]),
                  patch.object(VOLUME.subprocess, 'run', side_effect=calls) as run):
                self.assertEqual(VOLUME.main(), VOLUME.UNMUTE_NOT_SUBMITTED)
                self.assertEqual([call.args[0][2] for call in run.call_args_list], ['1', '2'])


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
    if [[ $CASE == disappear || $CASE == pre-submit ]]; then
        printf 'state: SETUP\\n' >"$FAKE/pcm"
        if [[ $CASE == pre-submit ]]; then exit 75; fi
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
if [[ $CASE == disappear || $CASE == pre-submit ]]; then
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

    def test_pre_submit_refusal_waits_for_strictly_newer_trigger(self):
        rc, calls, out, err = self.run_keeper('pre-submit')
        self.assertEqual(rc, -15)
        self.assertEqual(calls, ['100.1', '101.1'])
        self.assertIn('Endpoint unmute not submitted for trigger_time=100.1', err)
        self.assertIn('Endpoint armed for trigger_time=101.1', out)
        self.assertNotIn('Endpoint armed for trigger_time=100.1', out)

    def test_failed_transaction_waits_for_newer_trigger(self):
        rc, calls, out, err = self.run_keeper('uncertain')
        self.assertEqual(rc, -15)
        self.assertEqual(calls, ['100.1', '101.1'])
        self.assertIn('consecutive=1', err)
        self.assertIn('waiting for a newer trigger without replaying this one', err)
        self.assertIn('Endpoint armed for trigger_time=101.1', out)
        self.assertNotIn('Endpoint armed for trigger_time=100.1', out)

if __name__ == '__main__':
    unittest.main()
