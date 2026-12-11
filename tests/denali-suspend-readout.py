#!/usr/bin/env python3
"""Verify that suspend, residency and invalid evidence stay separate."""

from copy import deepcopy
from pathlib import Path
import runpy
import unittest

script = Path(__file__).resolve().parents[1] / 'scripts/denali-suspend-readout.py'
api = runpy.run_path(str(script))
compare, snapshots, OFFSET, STATS = (api[key] for key in ('compare', 'snapshots', 'OFFSET', 'STATS'))


def sample(index):
    text = f'''utc=2026-11-29T01:0{index}:00Z
boot_id=same-boot
release=test-kernel
{STATS}success={index}
{STATS}fail=0
{OFFSET}={index * 10_000_000_000}
/sys/class/power_supply/BAT1/energy_now=38128000
/sys/class/power_supply/ADP1/online=1
'''
    for mode in ('cxsd', 'aosd', 'ddr'):
        text += f'''--- /sys/kernel/debug/qcom_stats/{mode} ---
Count: 0
Last Entered At: 0
Last Exited At: 0
Accumulated Duration: 0
'''
    return text


class ReadoutTest(unittest.TestCase):
    def setUp(self):
        self.before, self.after = snapshots(sample(0) + sample(1))

    def test_os_sleep_with_zero_residency(self):
        result = compare(self.before, self.after)
        self.assertEqual(result['os_suspended_ns'], 10_000_000_000)
        self.assertEqual(result['residency'], 'no_counter_advance')
        self.assertEqual(result['ADP1_online'], ['1', '1'])

    def test_adsp_activity_does_not_pass_soc_residency(self):
        adsp = '''--- /sys/kernel/debug/qcom_stats/adsp ---
Count: {}
Last Entered At: 0
Last Exited At: 0
Accumulated Duration: {}
'''
        before = snapshots(sample(0) + adsp.format(12, 120))[0]
        after = snapshots(sample(1) + adsp.format(15, 160))[0]
        result = compare(before, after)
        self.assertEqual(result['subsystems']['adsp']['count_delta'], 3)
        self.assertEqual(result['subsystems']['adsp']['duration_ticks_delta'], 40)
        self.assertEqual(result['subsystems']['adsp_island']['status'], 'missing')
        self.assertEqual(result['residency'], 'no_counter_advance')

    def test_other_smem_subsystems_are_separate_from_soc_residency(self):
        apss = '''--- /sys/kernel/debug/qcom_stats/apss ---
Count: {}
Last Entered At: 0
Last Exited At: 0
Accumulated Duration: {}
'''
        cdsp = apss.replace('apss', 'cdsp')
        empty_soccp = '--- /sys/kernel/debug/qcom_stats/soccp ---\n'
        before, after = snapshots(sample(0) + apss.format(1, 100) + cdsp.format(9, 90) + empty_soccp
                                  + sample(1) + apss.format(2, 300) + cdsp.format(9, 150) + empty_soccp)
        result = compare(before, after)
        self.assertEqual(result['subsystems']['apss']['count_delta'], 1)
        self.assertEqual(result['subsystems']['cdsp']['count_delta'], 0)
        self.assertEqual(result['subsystems']['cdsp']['duration_ticks_delta'], 60)
        self.assertEqual(result['subsystems']['soccp']['status'], 'unreadable')
        self.assertEqual(result['residency'], 'no_counter_advance')

    def test_near_full_plateau_does_not_replace_pmic_readout(self):
        def gauge(name, cap, now, full):
            return ''.join(f'/sys/class/power_supply/{name}/{key}={value}\n'
                           for key, value in {'capacity': cap, 'energy_now': now,
                                              'energy_full': full, 'status': 'Discharging'}.items())
        before = gauge('BAT1', 100, 46680000, 46680000) + gauge('qcom-battmgr-bat', 100, 46680000, 46680000)
        after = gauge('BAT1', 100, 46680000, 46680000) + gauge('qcom-battmgr-bat', 98, 46213000, 46680000)
        base = '/sys/class/power_supply/BAT1/energy_now=38128000\n'
        gauges = compare(*snapshots(sample(0).replace(base, '') + before +
                                    sample(1).replace(base, '') + after))['energy_gauges']
        self.assertEqual(gauges['BAT1']['reported_drop_uWh'], 0)
        self.assertEqual(gauges['BAT1']['flags'], ['at_or_near_full', 'no_reported_energy_change'])
        self.assertEqual(gauges['qcom-battmgr-bat']['reported_drop_uWh'], 467000)
        self.assertEqual(gauges['qcom-battmgr-bat']['flags'], ['at_or_near_full'])

    def test_usb_topology_distinguishes_detach_empty_and_missing(self):
        mark = 'usb_inventory_version=1\n'
        rows = ('/sys/bus/usb/devices/3-1/idVendor=0b05\n'
                '/sys/bus/usb/devices/3-1/idProduct=1ace\n'
                '/sys/bus/usb/devices/3-1/sysfs_path=/sys/devices/platform/xhci/usb3/3-1\n')
        before = snapshots(sample(0) + mark + rows)[0]
        for tail, expected in [(mark + rows, 'unchanged'), (mark, 'changed'), ('', 'unrecorded'),
                               (mark + rows.splitlines()[0], 'incomplete')]:
            with self.subTest(expected=expected):
                result = compare(before, snapshots(sample(1) + tail)[0])['usb_topology']
                self.assertEqual(result['status'], expected)
                if expected == 'changed':
                    self.assertEqual(result['removed'], [('/sys/devices/platform/xhci/usb3/3-1', '0b05:1ace')])
                    self.assertEqual(result['after'], [])

    def test_apss_live_duration_drop_does_not_prove_a_counter_reset(self):
        apss = '''--- /sys/kernel/debug/qcom_stats/apss ---
Count: {}
Last Entered At: {}
Last Exited At: {}
Accumulated Duration: {}
'''
        before, after = snapshots(sample(0) + apss.format(54, 1005, 1000, 140000) +
                                  sample(1) + apss.format(64, 2000, 3000, 21000))
        result = compare(before, after)
        record = result['subsystems']['apss']
        self.assertEqual(record['status'], 'incomparable_adjusted_duration')
        self.assertEqual(record['open_interval_at_sample'], [True, False])
        self.assertEqual(record['count_delta'], 10)
        self.assertEqual(result['residency'], 'no_counter_advance')
        after['counters']['qcom_stats', 'apss']['Count'] = 53
        self.assertEqual(compare(before, after)['subsystems']['apss']['status'],
                         'counter_reset_or_wrap')

    def test_ddr_detail_keeps_opaque_states_separate_from_aggregate(self):
        header = '--- /sys/kernel/debug/qcom_stats/ddr_stats ---\n'
        row = 'DDR LPM Stat Name:0xd4\tcount:{}\tDuration (ticks):{}\n'
        freq = 'DDR Freq 200Mhz:\tCP IDX:1\tcount:1\tDuration (ticks):4096\n'
        before, after = snapshots(sample(0) + header + row.format(7, 31) + freq +
                                  sample(1) + header + row.format(7, 90))
        report = compare(before, after)
        self.assertEqual(report['ddr_lpm_detail']['modes'], {
            '0xd4': {'status': 'advanced', 'count_delta': 0, 'duration_ticks_delta': 59}})
        self.assertEqual(report['residency'], 'no_counter_advance')
        for raw, expected in [('', 'missing'), (header, 'unreadable'),
                              (header + row.format(7, 90) * 2, 'unreadable'),
                              (header + row.format(7, 90).replace('0xd4', '0xd0'), 'different_modes')]:
            with self.subTest(raw=raw):
                end = snapshots(sample(1) + raw)[0]
                self.assertEqual(compare(before, end)['ddr_lpm_detail']['status'], expected)
        end = snapshots(sample(1) + header + row.format(6, 30))[0]
        self.assertEqual(compare(before, end)['ddr_lpm_detail']['modes']['0xd4']['status'],
                         'counter_reset_or_wrap')

    def test_ddr_transition_window_is_not_os_suspend_interval(self):
        detail = '''--- /sys/kernel/debug/qcom_stats/ddr_stats ---
DDR LPM Stat Name:0xd4 count:{} Duration (ticks):{}
DDR LPM Stat Name:0xd0 count:{} Duration (ticks):{}
'''
        old = snapshots(sample(0) + detail.format(7, 30, 7, 60))[0]
        new = snapshots(sample(1) + detail.format(8, 50, 8, 140))[0]
        for shot, count, exit_at, duration in ((old, 7, 1000, 30), (new, 8, 1100, 50)):
            shot['counters']['qcom_stats', 'ddr'].update({
                'Count': count, 'Accumulated Duration': duration, 'Last Exited At': exit_at})
        report = compare(old, new)
        self.assertEqual(report['ddr_lpm_detail']['aggregate_exit_window'], {
            'exit_delta_ticks': 100, 'sum_detail_delta_ticks': 100, 'difference_ticks': 0})
        self.assertEqual(report['os_suspended_ns'], 10_000_000_000)
        new['ddr_lpm'][1] = 'DDR LPM Stat Name:0xd0 count:8 Duration (ticks):10'
        self.assertNotIn('aggregate_exit_window', compare(old, new)['ddr_lpm_detail'])

    def test_counter_advance(self):
        entry = self.after['counters']['qcom_stats', 'cxsd']
        entry.update({'Count': 1, 'Accumulated Duration': 100})
        self.assertEqual(compare(self.before, self.after)['residency'], 'counter_advance')

    def test_quantity_reset_not_zero(self):
        self.before['counters']['qcom_stats', 'cxsd']['Count'] = 5
        result = compare(self.before, self.after)
        self.assertEqual(result['residency'], 'inconclusive')
        self.assertEqual(result['modes']['cxsd']['status'], 'counter_reset_or_wrap')

    def test_missing_or_truncated(self):
        del self.after['counters']['qcom_stats', 'cxsd']
        del self.after['counters']['qcom_stats', 'ddr']['Accumulated Duration']
        result = compare(self.before, self.after)
        self.assertEqual(result['residency'], 'inconclusive')
        self.assertEqual(result['modes']['cxsd']['status'], 'missing')
        self.assertEqual(result['modes']['ddr']['status'], 'unreadable')

    def test_provider_mismatch(self):
        self.after['counters']['rpmh_stats', 'aosd'] = self.after['counters'].pop(('qcom_stats', 'aosd'))
        result = compare(self.before, self.after)
        self.assertEqual(result['residency'], 'inconclusive')
        self.assertEqual(result['modes']['aosd']['status'], 'ambiguous_source')

    def test_genpd_counts_not_physical_residency(self):
        raw = '''--- /sys/kernel/debug/pm_genpd/gpu_cx_gdsc/idle_states ---
State  Time(ms)       Usage      Rejected   Above      Below      S2idle
S0 {} {} 0 0 0 0
--- /sys/kernel/debug/pm_genpd/gpu_cx_gdsc/current_state ---
on
--- /sys/kernel/debug/pm_genpd/gpu_cx_gdsc/devices ---
'''
        b, a = snapshots(sample(0) + raw.format(100, 5) + sample(1) + raw.format(4000, 7))
        result = api['compare_genpd'](b, a)
        self.assertEqual(result['gpu_cx_gdsc']['state_counter_delta']['S0']['Usage'], 2)
        self.assertEqual(result['gpu_cx_gdsc']['current_state'], [['on'], ['on']])
        self.assertEqual(result['gpu_cx_gdsc']['devices'], [[], []])
        self.assertEqual(result['gpu_gx_gdsc']['status'], 'missing')
        self.assertEqual(compare(b, a)['residency'], 'no_counter_advance')

    def test_genpd_catches_reset_truncation_and_different_state(self):
        raw = '''--- /sys/kernel/debug/pm_genpd/power-domain-system/idle_states ---
State Time(ms) Usage Rejected Above Below S2idle
'''
        b = snapshots(sample(0) + raw + 'S0 0 5 0 0 0 10\n')[0]
        for row, expected in [('S0 0 4 0 0 0 10', 'counter_reset_or_wrap'),
                              ('S0 0 5 0 0 0', 'unreadable'),
                              ('S1 0 5 0 0 0 10', 'different_states'),
                              ('S0 0 5 0 0 0 10', 'unchanged')]:
            with self.subTest(row=row):
                a = snapshots(sample(1) + raw + row + '\n')[0]
                observed = api['compare_genpd'](b, a)['power-domain-system']
                self.assertEqual(observed['status'], expected)

    def test_wrong_boot_or_cycle(self):
        for key, val in [('boot_id', 'new-boot'), (STATS+'success', '2'), (STATS+'fail', '1'), (OFFSET, '0')]:
            with self.subTest(key=key):
                invalid = deepcopy(self.after)
                invalid['values'][key] = val
                with self.assertRaises(ValueError):
                    compare(self.before, invalid)


if __name__ == '__main__':
    unittest.main()
