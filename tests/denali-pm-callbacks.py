"""Synthetic archives only. Never arm a trace or read tracefs."""

import io
import json
import os
import runpy
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

api = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'scripts/denali-pm-callbacks.py'))
BOOT = '880b7372-de22-4d04-9d3e-57b461735c67'
BASELINE = f'2026-12-03T02:00:01+08:00\n7.4.0-rc4-Surface\n{BOOT}\nlocal global mono [boot] tai\n'
EVENTS = 'power/suspend_resume\npower/wakeup_source_activate\npower/device_pm_callback_start\npower/device_pm_callback_end\n'
DEVICES = api['DEVICES'] | {'wlan_phy_class': ('phy phy-1c0e000.phy.11', '1c0e000.phy'),
                            'nvme_phy_class': ('phy phy-1bfc000.phy.10', '1bfc000.phy')}
SECRET = 'private-name'


def trace(start=0, overlap=False, ports=None):
    lines = []
    usb_devices = {
        'dwc3_a600000': ('dwc3-qcom a600000.usb', 'soc@0'),
        'dwc3_a800000': ('dwc3-qcom a800000.usb', 'soc@0'),
        'hs_fd3000': ('snps-eusb2-hsphy fd3000.phy', 'soc@0'),
        'hs_fd9000': ('snps-eusb2-hsphy fd9000.phy', 'soc@0'),
        'combo_fd5000': ('qcom-qmp-combo-phy fd5000.phy', 'soc@0'),
        'combo_fda000': ('qcom-qmp-combo-phy fda000.phy', 'soc@0'),
        'xhci0': ('xhci-hcd xhci-hcd.0.auto', 'a600000.usb'),
        'xhci1': ('xhci-hcd xhci-hcd.1.auto', 'a800000.usb'),
        'usb1': ('usb usb1', 'xhci-hcd.0.auto'), 'usb2': ('usb usb2', 'xhci-hcd.0.auto'),
        'usb3': ('usb usb3', 'xhci-hcd.1.auto'), 'usb4': ('usb usb4', 'xhci-hcd.1.auto'),
        **{f'usb{i}_port1': (f'usb {i}-1', f'usb{i}') for i in (ports or ())},
    }
    devices = DEVICES if ports is None else DEVICES | usb_devices

    def emit(message, task=15772):
        stamp = start + len(lines) * 137
        lines.append(f'    {SECRET}-{task}   [000] .....  {stamp // 1000000}.{stamp % 1000000:06}: {message}\n')

    def callback(name, kind, action, task=15772, defer=False):
        dev, parent = devices[name]
        emit(f'device_pm_callback_start: {dev}, parent: {parent}, {kind}[{action}]', task)
        if not defer:
            emit(f'device_pm_callback_end: {dev}, err=0', task)

    emit('suspend_resume: suspend_enter[3] begin')
    emit('suspend_resume: suspend_enter[3] end')
    for phase in ('dpm_prepare', 'dpm_suspend', 'dpm_suspend_late', 'dpm_suspend_noirq', 'machine_suspend',
                  'dpm_resume_noirq', 'dpm_resume_early', 'dpm_resume'):
        action = 'resume' if phase.startswith('dpm_resume') else 'suspend'
        number = 3 if phase == 'machine_suspend' else 16 if action == 'resume' else 2
        emit(f'suspend_resume: {phase}[{number}] begin')
        if phase == 'dpm_prepare':
            for key in devices:
                callback(key, '', action)
        elif phase != 'machine_suspend':
            if phase.endswith('_noirq'):
                concurrent = overlap and phase == 'dpm_resume_noirq'
                callback('nvme_host', 'noirq power domain ', action, defer=concurrent)
                callback('wlan_host', 'noirq power domain ', action, 6600 if concurrent else 15772)
                if concurrent:
                    emit('device_pm_callback_end: qcom-pcie 1bf8000.pcie, err=0')
                callback('soc', 'noirq driver ', action)
                for key in ('nvme_phy', 'wlan_phy', 'dpu', 'gcc'):
                    callback(key, 'noirq power domain ', action)
                layer = 'noirq '
            elif phase.endswith(('_late', '_early')):
                layer = 'early ' if action == 'resume' else 'late '
            else:
                layer = ''
                callback('reg_dummy', 'class ', action)
                for key in ('soc', 'icc_1', 'icc_150', 'icc_174', 'icc_264', 'pwrctrl', 'pmu', 'keys'):
                    callback(key, 'bus ', action)
                for key in ('bt', 'dpu', 'touch'):
                    callback(key, 'driver ', action)
            for key in ('nvme_port', 'nvme', 'wlan_port', 'wlan'):
                callback(key, layer + 'bus ', action, 7900)
        if ports is not None and phase.endswith('_noirq'):
            for key in ('dwc3_a600000', 'dwc3_a800000', 'combo_fd5000', 'combo_fda000'):
                callback(key, 'noirq power domain ', action)
        if ports is not None and phase in ('dpm_suspend', 'dpm_resume'):
            branch = [('hs_fd3000', 'bus'), ('dwc3_a600000', 'driver'), ('xhci0', 'bus'),
                      ('usb1', 'type'), ('usb2', 'type'), ('hs_fd9000', 'bus'),
                      ('dwc3_a800000', 'driver'), ('xhci1', 'bus'), ('usb3', 'type'), ('usb4', 'type')]
            branch.extend((f'usb{i}_port1', 'type') for i in ports)
            for key, kind in branch if action == 'resume' else reversed(branch):
                callback(key, kind + ' ', action, 7900 if kind == 'type' else 15772)
        emit(f'suspend_resume: {phase}[{number}] end')
    emit('suspend_resume: dpm_complete[16] begin')
    callback('touch', '', 'resume')
    emit('suspend_resume: dpm_complete[16] end')
    return ''.join(lines)


def parse(data):
    return api['project'](data.encode())['cycles']


class Callbacks(unittest.TestCase):
    def test_measured_intervals_not_inferred_concurrency(self):
        a, b = parse(trace() + trace(2000000, True))
        self.assertNotIn('dpm_complete', a)
        self.assertNotIn('machine_suspend', a)
        self.assertIn('wlan_phy_class', a['dpm_prepare']['callbacks'])
        first, second = a['dpm_resume_noirq'], b['dpm_resume_noirq']
        self.assertEqual(first['pairs'], 11)
        self.assertEqual(first['wlan_start_minus_nvme_end_us'], 137)
        self.assertEqual(second['wlan_start_minus_nvme_end_us'], -274)
        self.assertEqual(first['host_overlap_us'], 0)
        self.assertEqual(second['host_overlap_us'], 137)
        self.assertTrue(first['callbacks']['wlan_host']['phase_task'])
        self.assertFalse(second['callbacks']['wlan_host']['phase_task'])
        self.assertFalse(a['dpm_resume_early']['callbacks']['wlan']['phase_task'])
        self.assertEqual(second['callbacks']['nvme_host']['duration_us'], 411)
        self.assertNotRegex(json.dumps(a), SECRET + '|15772|7900|pcie|soc@|spi0|parent:|machine_suspend')

    def test_usb_chains_are_per_cycle_and_the_default_is_unchanged(self):
        raw = (trace(ports=(1, 4)) + trace(2000000, ports=())).encode()
        normal = api['project'](raw)
        extended = api['project'](raw, usb=True)
        a, b = extended['cycles']
        for phase in ('dpm_prepare', 'dpm_suspend', 'dpm_resume'):
            devices = a[phase]['callbacks']
            self.assertTrue({'usb1_port1', 'usb4_port1', 'usb2', 'usb3', 'xhci0', 'xhci1', 'dwc3_a600000',
                             'dwc3_a800000', 'hs_fd3000', 'hs_fd9000'} <= devices.keys())
            self.assertNotIn('usb1_port1', b[phase]['callbacks'])
            self.assertEqual(devices['usb1']['duration_us'], 137)
        for phase in ('dpm_suspend_noirq', 'dpm_resume_noirq'):
            devices = a[phase]['callbacks']
            self.assertTrue({'combo_fd5000', 'combo_fda000', 'dwc3_a600000', 'dwc3_a800000'} <= devices.keys())
            self.assertNotIn('usb3', devices)
        self.assertFalse(a['dpm_suspend']['callbacks']['usb1_port1']['phase_task'])
        self.assertNotRegex(json.dumps(extended), SECRET + '|15772|7900|xhci-hcd|soc@|usb 1-1|parent:')
        for cycle in extended['cycles']:
            for phase in cycle.values():
                for key in api['USB_DEVICES'] | api['USB_PORTS']:
                    phase['callbacks'].pop(key, None)
        self.assertEqual(normal, extended)
        with self.assertRaises(ValueError):
            api['project'](trace().encode(), usb=True)

    def test_usb_identity_layer_and_port_continuity(self):
        data = trace(ports=(1,))
        for before, after in [
                ('usb usb1, parent: xhci-hcd.0.auto', 'usb usb1, parent: xhci-hcd.1.auto'),
                ('xhci-hcd.0.auto, parent: a600000.usb', 'xhci-hcd.0.auto, parent: a800000.usb'),
                ('dwc3-qcom a800000.usb', 'other a800000.usb'),
                ('usb 1-1, parent: usb1', 'usb 1-1, parent: usb2'),
                ('usb1, type [resume]', 'usb1, bus [resume]'),
                ('usb4, parent: xhci-hcd.1.auto, type [suspend]', 'usb4, parent: xhci-hcd.1.auto, bus [suspend]'),
                ('qcom-qmp-combo-phy fda000.phy', 'qcom-qmp-combo-phy fd5000.phy'),
                ('snps-eusb2-hsphy fd3000.phy', 'snps-eusb2-hsphy fd9000.phy')]:
            self.assertIn(before, data)
            with self.subTest(before=before), self.assertRaises(ValueError):
                api['project'](data.replace(before, after, 1).encode(), usb=True)
        for layer in ('[suspend]', 'type [suspend]', 'type [resume]'):
            lines = data.splitlines(keepends=True)
            i = next(i for i, line in enumerate(lines) if 'usb 1-1, parent: usb1, ' + layer in line)
            pair = lines[i:i+2]
            duplicate = [pair[0], pair[1].replace(pair[1].split(': ')[0], pair[0].split(': ')[0])]
            missing = {'[suspend]': 'unexpected callback', 'type [suspend]': 'before dependency',
                       'type [resume]': 'incomplete phase'}[layer]
            for replacement, error in [
                    ([], missing), (duplicate + pair, 'unexpected callback'),
                    ([line.replace('usb 1-1', 'usb 1-1.1') for line in pair], missing),
                    ([line.replace('usb 1-1', 'other 1-1') for line in pair], 'wrong USB driver')]:
                raw = ''.join(lines[:i] + replacement + lines[i+2:]).encode()
                api['project'](raw)  # The pairs in the trace are otherwise valid.
                with self.assertRaisesRegex(ValueError, error):
                    api['project'](raw, usb=True)
        with self.assertRaisesRegex(ValueError, 'wrong USB driver'):
            api['project'](data.replace('usb 1-1', 'other 1-1').encode(), usb=True)
        # A device below an external hub is outside this projection.
        nested, = api['project'](data.replace('usb 1-1', 'usb 1-1.1').encode(), usb=True)['cycles']
        self.assertNotIn('usb1_port1', nested['dpm_resume']['callbacks'])

    def test_usb_order_is_completion_not_just_start_time(self):
        lines = trace(ports=(1,)).splitlines(keepends=True)

        def find(tag, action):
            layers = tuple(f'{kind} [{action}]\n' for kind in ('type', 'driver', 'bus'))
            return next(i for i, line in enumerate(lines) if f'start: {tag},' in line and line.endswith(layers))

        for action in ('suspend', 'resume'):
            for first, second in [('usb 1-1', 'usb usb1'), ('usb usb2', 'xhci-hcd xhci-hcd.0.auto'),
                                  ('xhci-hcd xhci-hcd.1.auto', 'dwc3-qcom a800000.usb')]:
                if action == 'resume':
                    first, second = second, first
                i, j = find(first, action), find(second, action)
                self.assertLess(i, j)
                changed = lines.copy()
                prefix = lines[j].split('device_pm_callback_start:')[0]
                # The dependent starts before the other task finishes, same microsecond.
                changed.insert(j + 1, prefix.replace('-7900 ', '-6500 ').replace('-15772 ', '-6500 ')
                               + 'device_pm_callback_end: ' + first + ', err=0\n')
                for index in (i, i+1):
                    changed[index] = changed[index].replace('-7900 ', '-6500 ').replace('-15772 ', '-6500 ')
                del changed[i+1]
                raw = ''.join(changed).encode()
                api['project'](raw)
                with self.assertRaisesRegex(ValueError, 'before dependency'):
                    api['project'](raw, usb=True)

    def test_never_use_partial_target_phase(self):
        lines = trace().splitlines(keepends=True)
        full = parse(''.join(lines))
        for i in range(len(lines) - 3):
            with self.subTest(i=i), self.assertRaises(ValueError):
                parse(''.join(lines[:i]))
        for i in (1, 2, 3):
            self.assertEqual(parse(''.join(lines[:-i]) + '  cut-mid-line'), full)
        with self.assertRaises(ValueError):
            parse(trace() + trace(2000000)[:-500])

    def test_ancillary_events_and_unfinished_tail(self):
        lines = trace().splitlines(keepends=True)
        stamp = lines[1].split('suspend_resume:')[0]
        source = [lines[0], stamp + 'suspend_resume: freeze_processes[0] begin\n',
                  stamp + 'suspend_resume: freeze_processes[0] end\n'] + lines[1:]
        data = ''.join(source).encode()
        full = api['project'](data)
        self.assertFalse(full['last_complete_phase_unfinished'] or full['partial_final_line'])
        cut = ''.join(source[:-2]).encode()
        for tail in (b'', b'partial'):
            report = api['project'](cut + tail)
            self.assertTrue(report['last_complete_phase_unfinished'])
            self.assertEqual(report['partial_final_line'], bool(tail))
            self.assertEqual(report['cycles'], full['cycles'])
        for tail in (b'CPU:0 [LOST 2 EVENTS]', b'x' * 1025, b'invalid\n'):
            with self.assertRaises(ValueError):
                api['project'](cut + tail)
        with self.assertRaises(ValueError):
            api['project'](data.replace(b'freeze_processes', b'unknown'))

    def test_unrelated_punctuation_and_selected_duplicates(self):
        lines = trace().splitlines(keepends=True)
        i = next(i for i, x in enumerate(lines) if 'qcom-pcie 1bf8000.pcie' in x and 'noirq power domain [resume]' in x)
        pair = [lines[i], lines[i + 1].replace(lines[i + 1].split(': ')[0], lines[i].split(': ')[0])]
        with self.assertRaises(ValueError):
            parse(''.join(lines[:i] + pair + lines[i:]))
        extra = [line.replace('qcom-pcie 1bf8000.pcie', 'bus:1,2 name @foo/bar, third') for line in pair]
        result, = parse(''.join(lines[:i] + extra + lines[i:]))
        self.assertEqual(result['dpm_resume_noirq']['pairs'], 12)
        self.assertNotIn('foo', json.dumps(result))

    def test_wrong_driver_parent_task_phase_or_loss(self):
        data = trace()
        for before, after in [('ath12k_wifi7_pci 0004:01:00.0', 'ath12k_wifi7_pci 0006:01:00.0'),
                              ('qcom-pcie 1bf8000.pcie, parent: soc@0', 'qcom-pcie 1bf8000.pcie, parent: platform'),
                              ('qnoc-x1e80100 interconnect-1', 'qnoc-x1e80100 interconnect-2'),
                              ('phy-1c0e000.phy.11', 'phy-1c0e000.phy.bad'), ('err=0', 'err=-12'),
                              ('noirq power domain [resume]', 'noirq bus [resume]'),
                              ('suspend_enter[3]', 'suspend_enter[1]'), ('machine_suspend[3]', 'machine_suspend[1]'),
                              ('dpm_resume[16] end', 'dpm_complete[16] end'), ('early bus [resume]', 'early bus [suspend]'),
                              ('suspend_resume: dpm_resume[16] end', 'suspend_resume: dpm_resume[16] begin'),
                              ('private-name-7900', 'private-name-7901'), ('private-name-15772', 'private-name-15773'),
                              ('0.000137:', '0.999999:'), ('device_pm_callback_end:', 'LOST 1 EVENTS\n')]:
            self.assertIn(before, data)
            with self.subTest(before=before), self.assertRaises(ValueError):
                parse(data.replace(before, after, 1))

    def test_duplicate_or_missing_pairs(self):
        lines = trace().splitlines(keepends=True)
        i = next(i for i, x in enumerate(lines) if 'qcom-pcie 1c08000.pcie' in x and 'noirq power domain [resume]' in x)
        for pair in ([], [lines[i]], [lines[i + 1]], [lines[i]] * 2, [lines[i], lines[i]] + lines[i:i + 2],
                     [lines[i], lines[i + 1], lines[i + 1].replace('end:', 'start:'), lines[i + 1]]):
            with self.assertRaises(ValueError):
                parse(''.join(lines[:i] + pair + lines[i + 2:]))

    def test_metadata_and_private_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            files = {'baseline': BASELINE, 'events': EVENTS, 'trace.log': trace()}
            for key, data in files.items():
                (root / key).write_text(data)
            with patch.object(sys, 'argv', ['callbacks', temp]):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    api['main']()
                self.assertNotRegex(buf.getvalue(), f'{SECRET}|{BOOT}|2026-|trace.log')
                self.assertEqual(len(json.loads(buf.getvalue())['cycles']), 1)
                for key, data in [('baseline', BASELINE.replace('[boot]', '[global]')),
                                  ('baseline', BASELINE.replace('[boot]', 'x[boot]')),
                                  ('baseline', BASELINE.replace('rc4', 'rc7')), ('baseline', BASELINE.replace(BOOT, SECRET)),
                                  ('events', EVENTS + EVENTS), ('events', EVENTS.splitlines()[0]),
                                  ('trace.log', SECRET), ('trace.log', 'x' * (4 * 1024 * 1024 + 1))]:
                    (root / key).write_text(data)
                    buf = io.StringIO()
                    with redirect_stderr(buf), redirect_stdout(buf), self.assertRaises(SystemExit) as exitcode:
                        api['main']()
                    self.assertEqual(exitcode.exception.code, 2)
                    self.assertNotRegex(buf.getvalue(), f'{SECRET}|{BOOT}|Traceback|trace_sha256')
                    (root / key).write_text(files[key])
            (root / 'trace.log').write_text(trace(ports=(2,)))
            with patch.object(sys, 'argv', ['callbacks', '--usb', temp]), redirect_stdout(io.StringIO()) as buf:
                api['main']()
                self.assertIn('usb2_port1', json.loads(buf.getvalue())['cycles'][0]['dpm_resume']['callbacks'])
            (root / 'trace.log').unlink()
            (root / 'trace.log').symlink_to(root / 'baseline')
            with self.assertRaises(ValueError):
                api['archive'](root)
            (root / 'trace.log').unlink()
            os.mkfifo(root / 'trace.log')
            with self.assertRaises(ValueError):
                api['archive'](root)


if __name__ == '__main__':
    unittest.main()
