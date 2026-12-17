"""Synthetic, completed sleeps only. No real device access or journal calls."""

import io
import json
import re
import runpy
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

here = Path(__file__).resolve().parent
api = runpy.run_path(str(here.parent / 'scripts/denali-resume-journal.py'))
battery = runpy.run_path(str(here / 'denali-battery-cycle.py'))
project = api['project']
SECRET = 'never-emit-this'
BOOT = 'a' * 32
EXIT = '1970-01-01T08:31:52+08:00'
WLAN, NVME = '1c08000.pcie', '1bf8000.pcie'
EVENTS = 'journal_us_printk_us_label'


def receipt():
    rows = battery['press_receipt']()
    for row in rows:
        row['boot_id' if 'boot_id' in row else '_BOOT_ID'] = BOOT
    return rows


def event(delta, source, message, device=None):
    row = {'_BOOT_ID': BOOT, '_TRANSPORT': 'kernel', 'SYSLOG_FACILITY': '0',
           '__MONOTONIC_TIMESTAMP': str(112900000 + delta), '__REALTIME_TIMESTAMP': str(1912900000 + delta),
           '_SOURCE_MONOTONIC_TIMESTAMP': str(400000000 + source),
           '_SOURCE_BOOTTIME_TIMESTAMP': str(400000000 + source), 'MESSAGE': message}
    if device:
        row.update(_KERNEL_SUBSYSTEM=device[0], _KERNEL_DEVICE=device[1])
    return row


def logs():
    entry, leave = receipt()[3:5]
    mhi, pci = ('mhi', '+mhi:mhi0'), ('pci', '+pci:0004:01:00.0')
    wlan, nvme = ('platform', '+platform:' + WLAN), ('platform', '+platform:' + NVME)
    return [
        event(-2900000, -2890000, '') | entry,
        event(-300000, -2280000, f'qcom-pcie {WLAN}: Timeout waiting for L2 entry! LTSSM: 0x11', wlan),
        event(-299999, -2250000, 'Disabling non-boot CPUs ...'),
        event(-299999, -2200000, 'Enabling non-boot CPUs ...'),
        event(-299900, -2170000, 'CPU11 is up'),
        event(-299800, -1850000, f'qcom-pcie {NVME}: PCIe Gen.4 x4 link up', nvme),
        event(-299800, -1434000, f'qcom-pcie {WLAN}: PCIe Gen.3 x2 link up', wlan),
        event(-299700, -1375000, 'mhi mhi0: Requested to power ON', mhi),
        event(-299600, -1374986, 'mhi mhi0: Power on setup success', mhi),
        event(-299400, -1291000, 'mhi mhi0: Wait for device to enter SBL or Mission mode', mhi),
        event(-299300, -905000, 'ath12k_wifi7_pci 0004:01:00.0: qmi dma allocation failed (7274496 B type 1), '
              'will try later with small size', pci),
        event(-299200, -897000, 'ath12k_wifi7_pci 0004:01:00.0: chip_id 0x2 chip_family 0x3 board_id 0xff soc_id 0x1', pci),
        event(-299100, -823000, 'nvme nvme0: 12/0/0 default/read/poll queues', ('nvme', 'c241:0')),
        event(-200000, -201000, 'Restarting tasks: Starting'),
        event(-199000, -200000, 'Restarting tasks: Done'),
        event(0, 0, '') | leave,
        event(81000, 80000, 'mshw0485-touch spi0.0: touch controller initialized recoveries=7 resets=2',
              ('spi', '+spi:spi0.0')),
    ]


def report(rows):
    return project(rows, BOOT, receipt()[3:5])


def touch(ms, message):
    return event(ms * 1000, ms * 1000 - 70, 'mshw0485-touch spi0.0: ' + message, ('spi', '+spi:spi0.0'))


def timeout(ms, suffix='', stage='feedback-a1'):
    return touch(ms, f'touch controller initialization failed stage={stage} ret=-110 failures=47' + suffix)


def dispatch(ms, attempt):
    return touch(ms, f'dispatching post-resume A1 retry with OLED enabled (attempt {attempt}/3)')


class Resume(unittest.TestCase):
    def test_both_clocks_legacy_and_metadata(self):
        data = report(logs())
        self.assertEqual(data, project(logs(), BOOT, 1912))
        self.assertEqual(data[EVENTS][0], [-2900000, -2890000, 'pm_entry'])
        self.assertEqual(data[EVENTS][-2:], [[0, 0, 'pm_exit'], [81000, 80000, 'touch_init']])
        self.assertEqual([label for _, _, label in data[EVENTS][1:-2]],
                         ['wlan_l2_timeout', 'cpu_disable', 'cpu_enable', 'cpu11_up', 'nvme_link', 'wlan_link',
                          'mhi0_request', 'mhi0_setup', 'mhi0_wait', 'qmi_delayed', 'qmi_caps', 'nvme0_queues',
                          'thaw_start', 'thaw_done'])
        self.assertEqual(data['printk_gaps_us']['wlan_minus_nvme_link'], 416000)
        self.assertEqual(data['printk_gaps_us']['cpu_enable_to_exit'], 2200000)
        self.assertEqual(data['printk_gaps_us']['cpu_enable_to_qmi_caps'], 1303000)
        self.assertFalse(data['repeated'])
        self.assertNotRegex(json.dumps(data), BOOT + '|_BOOT|chip_id|board_id|pci:|touch_ready|connected|mission_mode')

    def test_missing_repeated_reversed_and_out_of_phase(self):
        rows = logs()
        self.assertFalse(report([rows[0], rows[-2]])['printk_gaps_us'])
        self.assertNotIn('wlan_minus_nvme_link', report(rows[:5] + rows[6:])['printk_gaps_us'])
        duplicate = report(rows[:7] + rows[6:])
        self.assertEqual(duplicate['repeated'], ['wlan_link'])
        self.assertNotIn('wlan_minus_nvme_link', duplicate['printk_gaps_us'])
        self.assertFalse(report(rows[:4] + rows[3:])['printk_gaps_us'])
        for k in ('MESSAGE', '_KERNEL_DEVICE'):
            rows[5][k], rows[6][k] = rows[6][k], rows[5][k]
        self.assertEqual(report(rows)['printk_gaps_us']['wlan_minus_nvme_link'], -416000)
        rows[5].update(_SOURCE_MONOTONIC_TIMESTAMP='400001000', _SOURCE_BOOTTIME_TIMESTAMP='400001000',
                       __MONOTONIC_TIMESTAMP='112901000')
        post = report(rows[:5] + rows[6:-1] + [rows[5], rows[-1]])
        self.assertNotIn('wlan_minus_nvme_link', post['printk_gaps_us'])

    def test_usb_dwc3_xhci_root_and_direct_device_have_distinct_labels(self):
        events = [
            event(-1100000, -2614041, 'dwc3-qcom a800000.usb: port-1 HS-PHY not in L2',
                  ('platform', '+platform:a800000.usb')),
            event(-1099000, -2611983, 'dwc3-qcom a600000.usb: port-1 HS-PHY not in L2',
                  ('platform', '+platform:a600000.usb')),
            event(-250000, -820000, 'xhci-hcd xhci-hcd.1.auto: xHC error in resume, USBSTS 0x1000, Reinit',
                  ('platform', '+platform:xhci-hcd.1.auto')),
            event(-249000, -819000, 'usb usb3: root hub lost power or was reset', ('usb', 'c189:256')),
            event(-248000, -818000, 'usb usb4: root hub lost power or was reset', ('usb', 'c189:384')),
            event(-247000, -813685, 'usb 3-1: reset high-speed USB device number 4 using xhci-hcd', ('usb', 'c189:259')),
            event(105000, 104000, 'usb 3-1: USB disconnect, device number 4', ('usb', 'c189:259')),
            event(1000000, 999000, 'usb 4-1: new SuperSpeed Plus Gen 2x1 USB device number 2 using xhci-hcd',
                  ('usb', '+usb:4-1')),
        ]
        original = logs()
        rows = sorted(original + events, key=lambda r: int(r['__MONOTONIC_TIMESTAMP']))
        result = report(rows)
        self.assertEqual(result['format_version'], 3)
        usb = [e for e in result[EVENTS] if e[-1] in api['USB_LABELS']]
        self.assertEqual([e[-1] for e in usb],
                         ['dwc3_a800000_hs_not_in_l2', 'dwc3_a600000_hs_not_in_l2', 'xhci1_reinit',
                          'usb3_root_loss_notice', 'usb4_root_loss_notice', 'usb3_port1_reset',
                          'usb3_port1_disconnect', 'usb4_port1_new'])
        self.assertEqual(usb[-3][:2], [-247000, -813685])
        self.assertEqual(result['printk_gaps_us'], report(original)['printk_gaps_us'])
        self.assertNotRegex(json.dumps(result), 'USBSTS|c189|device number|xhci-hcd|Gen 2x1')
        for row in events:
            self.assertRegex(row['MESSAGE'], api['FILTER'])
            for changes in ({'_TRANSPORT': 'journal'}, {'SYSLOG_FACILITY': '1'}, {'_KERNEL_DEVICE': None},
                            {'_KERNEL_SUBSYSTEM': 'scsi'}, {'_KERNEL_DEVICE': ['usb']},
                            {'MESSAGE': row['MESSAGE'] + SECRET}):
                self.assertIsNone(api['classify'](row | changes))
        saved = result | {'cycle_sha256': 'abc'}
        self.assertEqual(api['replay'](saved, receipt()[3:5], 'abc'), result)
        for version in (1, 2):
            with self.assertRaisesRegex(ValueError, 'invalid label'):
                api['replay'](saved | {'format_version': version, 'window_us_from_pm_exit': [-2900000, 5000000]},
                              receipt()[3:5], 'abc')

    def test_usb_enumeration_metadata_changes_after_devt_assignment(self):
        classify = api['classify']
        for bus in range(1, 5):
            base = (bus - 1) * 128
            for num in (2, 9, 10, 99, 100, 120, 127):
                address, char = f'+usb:{bus}-1', f'c189:{base + num - 1}'
                for op, valid, wrong in [('new', address, char), ('reset', char, address)]:
                    msg = f'usb {bus}-1: {op} full-speed USB device number {num} using xhci-hcd'
                    self.assertEqual(classify(event(0, 0, msg, ('usb', valid))), f'usb{bus}_port1_{op}')
                    for mismatch in (wrong, f'c188:{base + num - 1}', f'c189:{base + num}', f'+usb:{bus}-2'):
                        self.assertIsNone(classify(event(0, 0, msg, ('usb', mismatch))))
                    self.assertIsNone(classify(event(0, 0, msg.replace('-1:', '-1.1:'), ('usb', valid))))
            for num in (0, 1, '02', 128, 999):
                msg = f'usb {bus}-1: new low-speed USB device number {num} using xhci-hcd'
                self.assertIsNone(classify(event(0, 0, msg, ('usb', f'+usb:{bus}-1'))))
            msg = f'usb usb{bus}: root hub lost power or was reset'
            self.assertIsNone(classify(event(0, 0, msg, ('usb', f'c189:{base + 1}'))))
            self.assertIsNone(classify(event(0, 0, msg, ('usb', f'+usb:usb{bus}'))))

    def test_usb_platform_metadata_repetitions_and_five_second_tail(self):
        for name, driver, msg, label in [
                ('a600000.usb', 'dwc3-qcom', 'failed to disable interconnect: -5', 'dwc3_a600000_icc_disable_failed'),
                ('a800000.usb', 'dwc3-qcom', 'failed to enable interconnect: -22', 'dwc3_a800000_icc_enable_failed'),
                ('xhci-hcd.0.auto', 'xhci-hcd', 'Controller Save State failed -110', 'xhci0_save_failed'),
                ('xhci-hcd.1.auto', 'xhci-hcd', 'Controller Save State failed, USBSTS 0x00000011', 'xhci1_save_failed'),
                ('xhci-hcd.0.auto', 'xhci-hcd', 'Suspend Save Error (SRE), USBSTS 0x00000f00', 'xhci0_save_error'),
                ('xhci-hcd.1.auto', 'xhci-hcd', 'Controller not ready at resume -110', 'xhci1_not_ready'),
                ('xhci-hcd.0.auto', 'xhci-hcd', 'WARN: xHC restore state timeout', 'xhci0_restore_timeout'),
                ('xhci-hcd.0.auto', 'xhci-hcd', 'WARNING: Host System Error', 'xhci0_host_error'),
                ('xhci-hcd.1.auto', 'xhci-hcd', 'Abort failed to stop command ring: -110', 'xhci1_abort_failed'),
                ('xhci-hcd.0.auto', 'xhci-hcd', 'xHCI host controller not responding, assume dead',
                 'xhci0_not_responding'),
                ('xhci-hcd.0.auto', 'xhci-hcd', 'port 3-1 resume PLC timeout', 'xhci0_bus3_port1_plc_timeout'),
                ('xhci-hcd.1.auto', 'xhci-hcd', 'HC died; cleaning up', 'xhci1_died')]:
            row = event(5000000, 5000000, f'{driver} {name}: {msg}', ('platform', '+platform:' + name))
            self.assertEqual(api['classify'](row), label)
            self.assertRegex(row['MESSAGE'], api['FILTER'])
            for dev in ('+platform:xhci-hcd.1.auto', '+platform:a800000.usb', '+platform:xhci-hcd.0.auto'):
                if dev != row['_KERNEL_DEVICE']:
                    self.assertIsNone(api['classify'](row | {'_KERNEL_DEVICE': dev}))
            self.assertEqual(report(logs() + [row, row])['repeated'], [label])
            late = row | {'__MONOTONIC_TIMESTAMP': '117900001', '_SOURCE_MONOTONIC_TIMESTAMP': None}
            self.assertEqual(report(logs() + [late]), report(logs()))
            with self.assertRaisesRegex(ValueError, 'mixed or unordered journal'):
                report(logs() + [row | {'_BOOT_ID': 'b' * 32}])
            with self.assertRaisesRegex(ValueError, 'missing or conflicting'):
                report(logs() + [row | {'_SOURCE_BOOTTIME_TIMESTAMP': None}])

    def test_touch_attempts_not_merged_or_called_usable(self):
        rows = logs()
        spi = ('spi', '+spi:spi0.0')
        bad = event(1000, 1, 'mshw0485-touch spi0.0: touch controller initialization failed stage=feedback-a1 '
                    'ret=-110 failures=1; waiting for OLED enable', spi)
        retry = event(2000, 2, 'mshw0485-touch spi0.0: dispatching post-resume A1 retry with OLED enabled '
                      '(attempt 2/3)', spi)
        result = report(rows[:-1] + [bad, retry, rows[-1]])
        self.assertEqual([v[-1] for v in result[EVENTS][-3:]],
                         ['touch_a1_timeout_parked', 'touch_a1_dispatch_2', 'touch_init'])

    def test_late_panel_gated_dispatch_and_first_heat_are_distinct(self):
        for opened in (30451, 60266):
            extra = [touch(100, 'panel reset notification #3'),
                     touch(1242, 'feedback A1: wait for reply IRQ/pending failed: -110 (response 0)'),
                     timeout(1244, '; waiting for OLED enable'), dispatch(opened + 969, 2),
                     touch(opened + 1932, 'touch controller initialized recoveries=42 resets=3'),
                     touch(90000, 'touch input ready after first valid Heat frame'),
                     touch(90001, 'touch input ready after first valid Heat frame')]
            data = report(logs()[:-1] + extra)
            self.assertEqual(data['format_version'], 3)
            self.assertEqual(data['window_us_from_pm_exit'], [-2900000, 90000000])
            self.assertEqual([v[-1] for v in data[EVENTS][-6:]],
                             ['touch_reset', 'touch_a1_first_wait_timeout', 'touch_a1_timeout_parked',
                              'touch_a1_dispatch_2', 'touch_init', 'touch_heat'])
            self.assertEqual(data[EVENTS][-1][:2], [90000000, 89999930])
            self.assertFalse(data['repeated'])
            for row in extra:
                self.assertRegex(row['MESSAGE'], api['FILTER'])
            before = report(logs()[:-1] + extra + [event(92000000, 92000000, 'PM: suspend entry (deep)')])
            self.assertNotIn('touch_heat', str(before))
            self.assertEqual('touch_init' in str(before), opened == 30451)

    def test_failed_attempts_and_unrelated_timeouts(self):
        extra = [timeout(1264, '; retrying'), dispatch(1770, 2), timeout(3725, '; retrying'),
                 dispatch(4227, 3), timeout(6185)]
        data = report(logs()[:-1] + extra)
        self.assertEqual(data['repeated'], ['touch_a1_timeout_retry'])
        self.assertEqual([v[-1] for v in data[EVENTS][-5:]],
                         ['touch_a1_timeout_retry', 'touch_a1_dispatch_2', 'touch_a1_timeout_retry',
                          'touch_a1_dispatch_3', 'touch_a1_timeout_no_retry'])
        self.assertNotRegex(json.dumps(data), 'touch_init|exhausted|failures|feedback')
        self.assertEqual(api['classify'](timeout(1269, '; retrying', 'set-feature05')),
                         'touch_feature05_timeout_retry')
        self.assertEqual(api['classify'](timeout(3000, stage='device-descriptor')), 'touch_other_failure')
        other = timeout(500, '; retrying')
        other['MESSAGE'] = other['MESSAGE'].replace('-110', '-5')
        self.assertEqual(api['classify'](other), 'touch_other_failure')
        for row in [timeout(1, '; waiting for OLED enable', 'set-feature05'), timeout(1, stage=SECRET),
                    dispatch(1, 1), dispatch(1, 4), touch(1, 'feedback A1: wait for reply IRQ/pending failed: '
                                                        '-110 (response 1)')]:
            self.assertIsNone(api['classify'](row))

    def test_extended_tail_only_for_exact_touch_messages(self):
        extra = [timeout(6170), dispatch(8713, 3), touch(9200, 'touch input ready after first valid Heat frame')]
        for row in extra:
            for change in ({'_KERNEL_DEVICE': '+spi:spi0.1'}, {'_KERNEL_SUBSYSTEM': 'input'},
                           {'SYSLOG_FACILITY': '1'}, {'MESSAGE': row['MESSAGE'] + ' ' + SECRET}):
                self.assertIsNone(api['classify'](row | change))
        late = logs()[6] | {'__MONOTONIC_TIMESTAMP': '117900001', '_SOURCE_MONOTONIC_TIMESTAMP': 'bad'}
        self.assertEqual(report(logs() + [late]), report(logs()))
        extra[1].pop('_SOURCE_MONOTONIC_TIMESTAMP')
        with self.assertRaises(ValueError):
            report(logs() + extra)

    def test_replay_keeps_legacy_window_and_labels(self):
        saved = report(logs()) | {'cycle_sha256': 'abc'}
        v2 = saved | {'format_version': 2}
        self.assertEqual(api['replay'](v2, receipt()[3:5], 'abc') | {'cycle_sha256': 'abc'}, v2)
        legacy = saved | {'window_us_from_pm_exit': [-2900000, 5000000],
                          EVENTS: saved[EVENTS][:-1] + [[1200000, 1200000, 'touch_failed'],
                                                        [1800000, 1800000, 'touch_retry']]}
        del legacy['format_version']
        data = api['replay'](legacy, receipt()[3:5], 'abc')
        self.assertEqual(data['format_version'], 1)
        self.assertEqual(data[EVENTS], legacy[EVENTS])
        for invalid in (legacy | {'format_version': 2}, legacy | {'window_us_from_pm_exit': [-2900000, 5000001]},
                        saved | {'format_version': 1}, saved | {'format_version': 4},
                        saved | {'format_version': True}, saved | {EVENTS: saved[EVENTS] + [[6000000, 6000000, 'wlan_link']]}):
            with self.assertRaises(ValueError):
                api['replay'](invalid, receipt()[3:5], 'abc')

    def test_wrong_sender_device_prefix_or_payload(self):
        for row in logs()[1:15] + logs()[-1:]:
            for change in ({'_TRANSPORT': 'journal'}, {'SYSLOG_FACILITY': '1'}, {'_KERNEL_DEVICE': '+spi:spi1.0'},
                           {'_KERNEL_SUBSYSTEM': 'input'}, {'MESSAGE': row['MESSAGE'] + SECRET},
                           {'MESSAGE': SECRET + row['MESSAGE']}, {'MESSAGE': row['MESSAGE'] + '\n'}, {'MESSAGE': [3]}):
                self.assertIsNone(api['classify'](row | change))
        for idx, wrong in [(6, '+platform:' + NVME), (7, '+mhi:mhi1'), (10, '+pci:0006:01:00.0'),
                           (12, 'c241:1'), (12, 'char0'), (12, None)]:
            self.assertIsNone(api['classify'](logs()[idx] | {'_KERNEL_DEVICE': wrong}))

    def test_missing_conflicting_skewed_or_unordered_time(self):
        for index, stamp in [(0, '390000000'), (2, '399000000'), (4, None), (15, '0'), (-1, '490000001')]:
            rows = logs()
            rows[index].update(_SOURCE_MONOTONIC_TIMESTAMP=stamp, _SOURCE_BOOTTIME_TIMESTAMP=stamp)
            with self.assertRaises(ValueError):
                report(rows)
        for change in ({'_BOOT_ID': 'b' * 32}, {'__MONOTONIC_TIMESTAMP': '0'}, {'_SOURCE_BOOTTIME_TIMESTAMP': '3'}):
            rows = logs()
            rows[5].update(change)
            with self.assertRaises(ValueError):
                report(rows)

    def test_adjacent_cycles_and_pm_edges(self):
        rows = logs()
        for invalid in (rows[1:], rows[:-2], rows[:1] + rows, rows[:-1] + rows[-2:],
                        [rows[0] | {'__REALTIME_TIMESTAMP': '3'}, *rows[1:]],
                        [rows[0] | {'SYSLOG_FACILITY': '1'}, *rows[1:]],
                        [*rows[:4], event(-299900, -2190000, 'PM: suspend entry (s2idle)'), *rows[4:]]):
            with self.assertRaises(ValueError):
                report(invalid)
        result = report([*rows, event(162000, 162000, 'PM: suspend entry (deep)')])
        self.assertEqual(result['window_us_from_pm_exit'], [-2900000, 80999])
        self.assertEqual(result[EVENTS][-1][-1], 'pm_exit')
        result = report(rows + [rows[-1] | {'__MONOTONIC_TIMESTAMP': '202900001'}])
        self.assertFalse(result['repeated'])

    def test_bounded_kernel_only_command_and_offline_cli(self):
        expected = report(logs())
        private = {SECRET: SECRET, '_UID': SECRET}
        output = b'\n'.join(json.dumps(r | private).encode() for r in reversed(logs()))
        with tempfile.TemporaryDirectory() as tmp:
            path, saved = Path(tmp) / 'cycle', Path(tmp) / 'saved'
            path.write_text('\n'.join(map(json.dumps, receipt())))
            argv = ['test', '--cycle', str(path)]
            buf = io.StringIO()
            with (patch.object(subprocess, 'run', return_value=Mock(stdout=output)) as run,
                  patch.object(sys, 'argv', argv), redirect_stdout(buf)):
                api['main']()
            self.assertEqual(run.call_count, 1)
            cmd, = run.call_args.args
            self.assertIn('--boot=' + BOOT, cmd)
            self.assertEqual(cmd[-2:], ['_TRANSPORT=kernel', 'SYSLOG_FACILITY=0'])
            self.assertIn('--lines=4097', cmd)
            self.assertNotIn('--follow', cmd)
            self.assertEqual(run.call_args.kwargs['timeout'], 20)
            pattern, = [v[7:] for v in cmd if v.startswith('--grep=')]
            for row in logs():
                self.assertRegex(row['MESSAGE'], pattern)
            self.assertNotRegex(SECRET + logs()[10]['MESSAGE'], pattern)
            self.assertNotIn(SECRET, buf.getvalue())
            result = json.loads(buf.getvalue())
            self.assertEqual(result, expected | {'cycle_sha256': result['cycle_sha256']})
            saved.write_text(json.dumps(result | {'printk_gaps_us': SECRET, 'extra': SECRET}))
            buf = io.StringIO()
            with (patch.object(subprocess, 'run', side_effect=AssertionError),
                  patch.object(sys, 'argv', [*argv, '--replay', str(saved)]), redirect_stdout(buf)):
                api['main']()
                self.assertEqual(json.loads(buf.getvalue()), result)
                path.write_text(path.read_text() + '\n')
                with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                    api['main']()

    def test_offline_untrusted_minimized_values(self):
        saved = report(logs()) | {'cycle_sha256': '123'}
        for change in ({'cycle_sha256': '456'}, {'pm_edges_sha256': 'other'},
                       {'window_us_from_pm_exit': [-2900000, 90000001]},
                       {EVENTS: saved[EVENTS][:-2]}, {EVENTS: saved[EVENTS][1:]},
                       *({EVENTS: saved[EVENTS] + [extra]} for extra in (
                           [90000, 90000, SECRET], [90000, 70000, 'touch_init'], [True, 90000, 'touch_init'],
                           [90000, 90000, 'pm_exit'], [90000, 90000, 'touch_init', SECRET]))):
            with self.assertRaises(ValueError):
                api['replay'](saved | change, receipt()[3:5], '123')

    def test_truncation_or_error_never_echo_payload(self):
        for item in (Mock(stdout=b'{}\n' * 4097), Mock(stdout=SECRET.encode()), PermissionError(SECRET),
                     subprocess.TimeoutExpired(SECRET, 20)):
            buf = io.StringIO()
            with (patch.object(sys, 'argv', ['test', '--archived', BOOT, EXIT]),
                  patch.object(subprocess, 'run', side_effect=[item]), redirect_stderr(buf), redirect_stdout(buf),
                  self.assertRaises(SystemExit) as rc):
                api['main']()
            self.assertEqual(rc.exception.code, 2)
            self.assertNotRegex(buf.getvalue(), re.escape(SECRET) + '|' + BOOT + '|Traceback|printk_gaps_us')


if __name__ == '__main__':
    unittest.main()
