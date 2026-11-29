#!/usr/bin/env python3
"""Exercise the holder-off wrapper against fake sysfs, user services and trace."""

import os
from pathlib import Path
import pty
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
WRAPPER = ROOT / 'scripts/denali-fullio-holder-s2idle.sh'


class HolderSuspend(unittest.TestCase):
    def run_case(self, option='', *, fails=False, keeper_fails=False,
                 power=1, battery_status='Discharging', power_changes=False):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)

            def put(name, content, executable=False):
                path = base / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content)
                if executable:
                    path.chmod(0o755)
                return path

            mode = put('sys/power/mem_sleep', 's2idle [deep]\n')
            put('sys/class/power_supply/ADP1/online', f'{power}\n')
            put('sys/class/power_supply/BAT1/status', f'{battery_status}\n')
            put('sys/class/drm/card0-DP-1/status', 'disconnected\n')
            put('proc/asound/card0/pcm0p/sub0/status', 'state: RUNNING\n')
            log = put('calls', '')
            code = WRAPPER.read_text()
            self.assertEqual(code.count(' && $EUID == 0'), 1)
            for path in ('/sys/', '/proc/'):
                code = code.replace(path, f'{base}{path}')
            put('wrapper', code.replace(' && $EUID == 0', ''))
            put('bin/runuser', '''#!/usr/bin/env bash
set -eu
case "$*" in
  *' stop fullio-graph-holder.service')
    echo stop >> "$FAKE/calls"
    echo closed > "$FAKE/proc/asound/card0/pcm0p/sub0/status"
    if [[ $POWER_CHANGES == 1 ]]; then echo 1 > "$FAKE/sys/class/power_supply/ADP1/online"; fi ;;
  *' start fullio-graph-holder.service') echo start >> "$FAKE/calls" ;;
  *' is-active --quiet fullio-endpoint-keeper.service') test ! -f "$FAKE/keeper-failed" ;;
  *' is-active --quiet fullio-graph-holder.service') : ;;
  *' pw-dump')
    if grep -q RUNNING "$FAKE/proc/asound/card0/pcm0p/sub0/status"; then
      echo '[{"type":"PipeWire:Interface:Node","info":{"state":"running","props":{"node.name":"fullio-graph-holder","media.class":"Stream/Output/Audio"}}}]'
    else
      echo '[]'
    fi ;;
  *) exit 99 ;;
esac
''', executable=True)
            put('denali-suspend-trace.sh', '''#!/usr/bin/env bash
set -eu
[[ $(<"$FAKE/proc/asound/card0/pcm0p/sub0/status") == closed ]]
mode=$(<"$FAKE/sys/power/mem_sleep")
case "$1:$mode" in
  'deep:s2idle [deep]') ;;
  s2idle:s2idle) printf '[s2idle] deep\\n' > "$FAKE/sys/power/mem_sleep" ;;
  *) exit 99 ;;
esac
shift 2
printf 'trace=%s\\n' "$*" >> "$FAKE/calls"
if [[ $KEEPER_FAILS == 1 ]]; then touch "$FAKE/keeper-failed"; fi
[[ $TRACE_FAILS == 0 ]]
''')
            env = dict(os.environ, PATH=f'{base}/bin:{os.environ["PATH"]}', FAKE=str(base),
                       SUDO_USER='keke', SUDO_UID='1000', TRACE_FAILS=str(int(fails)),
                       KEEPER_FAILS=str(int(keeper_fails)), POWER_CHANGES=str(int(power_changes)))
            master, slave = pty.openpty()
            try:
                cmd = ['bash', str(base / 'wrapper'), str(base / 'output')]
                if option:
                    cmd.append(option)
                proc = subprocess.run(cmd, stdin=slave, stdout=slave, stderr=slave,
                                      env=env, timeout=10, check=False)
            finally:
                os.close(slave)
                os.close(master)
            return proc.returncode, log.read_text().splitlines(), mode.read_text().strip()

    def test_deep_leaves_mode_untouched_and_restores_holder(self):
        self.assertEqual(self.run_case('--deep'),
                         (0, ['stop', 'trace=--request-after-auth', 'start'], 's2idle [deep]'))

    def test_deep_trace_error_restores_holder_without_retry(self):
        self.assertEqual(self.run_case('--deep', fails=True),
                         (1, ['stop', 'trace=--request-after-auth', 'start'], 's2idle [deep]'))

    def test_failed_keeper_is_not_restarted(self):
        self.assertEqual(self.run_case('--deep', keeper_fails=True),
                         (1, ['stop', 'trace=--request-after-auth'], 's2idle [deep]'))

    def test_default_restores_mode_and_holder(self):
        self.assertEqual(self.run_case(),
                         (0, ['stop', 'trace=--request-after-auth --adsp-glink', 'start'], 'deep'))

    def test_battery_psci_selects_s2idle_and_restores_holder(self):
        self.assertEqual(self.run_case('--battery-psci-system', power=0),
                         (0, ['stop', 'trace=--request-after-auth --psci-system', 'start'], 'deep'))

    def test_ac_psci_profile_leaves_existing_guard(self):
        self.assertEqual(self.run_case('--psci-system', power=0), (2, [], 's2idle [deep]'))
        self.assertEqual(self.run_case('--psci-system'),
                         (0, ['stop', 'trace=--request-after-auth --psci-system', 'start'], 'deep'))

    def test_battery_psci_result_is_opt_in_and_restores_holder(self):
        self.assertEqual(self.run_case('--battery-psci-result'), (2, [], 's2idle [deep]'))
        self.assertEqual(self.run_case('--battery-psci-result', power=0),
                         (0, ['stop', 'trace=--request-after-auth --psci-result', 'start'], 'deep'))

    def test_battery_gpu_profile_is_opt_in_and_restores_holder(self):
        self.assertEqual(self.run_case('--battery-gpu-stop'), (2, [], 's2idle [deep]'))
        self.assertEqual(self.run_case('--battery-gpu-stop', power=0),
                         (0, ['stop', 'trace=--request-after-auth --gpu-stop', 'start'], 'deep'))

    def test_battery_precondition_and_source_change(self):
        self.assertEqual(self.run_case('--battery-psci-system'), (2, [], 's2idle [deep]'))
        self.assertEqual(self.run_case('--battery-psci-system', power=0, battery_status='Unknown'),
                         (2, [], 's2idle [deep]'))
        self.assertEqual(self.run_case('--battery-psci-system', power=0, power_changes=True),
                         (2, ['stop', 'start'], 's2idle [deep]'))

    def test_invalid_option_never_touches_holder(self):
        self.assertEqual(self.run_case('--invalid'), (2, [], 's2idle [deep]'))


if __name__ == '__main__':
    unittest.main()
