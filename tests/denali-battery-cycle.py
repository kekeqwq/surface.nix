"""Synthetic Denali receipts only. No hardware, suspend or real-time waits."""
import io
import json
import os
import runpy
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, call, patch

api = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'scripts/denali-battery-cycle.py'))
preflight, stability, replay = (api[k] for k in ('preflight', 'stability', 'replay'))


PCIE_WAKE = {'wlan_port': 'disabled', 'wlan': 'disabled', 'nvme_port': 'enabled', 'nvme': 'disabled'}


DP_CONTROL = {'ae90000': 'auto', 'ae98000': 'auto'}


def add_dp_pm(row):
    row['policy']['dp_control'] = DP_CONTROL.copy()
    row['dp_runtime'] = {}
    for host in DP_CONTROL:
        status = 'suspended' if host == 'ae90000' else 'active'
        row['dp_runtime'][host] = {'status': status, 'mono_s': row['mono_s'] + 0.1, 'boot_s': row['boot_s'] + 0.1,
                                   'read_s': 0.002, 'active_ms': 0, 'suspended_ms': 0,
                                   status + '_ms': int(row['mono_s'] * 1000) - 500}


def usb_settings():
    # The xHCI instance number and bus IDs are observations, not port IDs.
    return {host: {'control': 'on',
                   'xhci': {'node': f'xhci-hcd.{idx}.auto', 'control': 'on', 'wakeup': 'disabled'},
                   'usb2': {'node': f'usb{bus}', 'control': 'auto', 'wakeup': 'disabled'},
                   'usb3': {'node': f'usb{bus + 1}', 'control': 'auto', 'wakeup': 'disabled'}}
            for host, idx, bus in [('a600000.usb', 4, 3), ('a800000.usb', 9, 1)]}


def add_usb_pm(row):
    settings = usb_settings()
    row['policy']['usb_pm'] = settings
    row['usb_runtime_status'] = {name: 'active' for name in settings}
    for chain in settings.values():
        for role in ('xhci', 'usb2', 'usb3'):
            row['usb_runtime_status'][chain[role]['node']] = 'active' if role == 'xhci' else 'suspended'


def sample(kind, boot, mono, energy, cycles):
    power = {name: {'online': '0'} for name in api['INPUTS']}
    for name in api['GAUGES']:
        power[name] = {'capacity': str(energy // 480000), 'status': 'Discharging',
                       'energy_now': str(energy), 'energy_full': '48000000',
                       'boot_s': boot + 0.001, 'mono_s': mono + 0.001, 'read_s': 0.0005}
    fields = {'Count': 5 + cycles, 'Last Entered At': 100 + cycles * 1000,
              'Last Exited At': 200 + cycles * (900 + 1500 * api['TICKS_PER_S']),
              'Accumulated Duration': 5000 + cycles * 1500 * api['TICKS_PER_S']}
    return {
        'kind': kind, 'boot_s': boot, 'mono_s': mono, 'power': power, 'boot_id': 'this-boot',
        'counters': {'success': str(cycles), 'fail': '0'}, 'kernel': '7.4.0-rc4-Surface',
        'current': '/nix/store/example', 'booted': '/nix/store/example',
        'mem_sleep': 's2idle [deep]', 'pm_test': '[none] core processors platform devices freezer',
        'last_wake_irq': '119' if cycles else None, 'irq_actions': 'pmic_pwrkey' if cycles else None,
        'usb': {f'usb{k}': ['1d6b', '0002' if k % 2 else '0003'] for k in range(1, 5)},
        'displays': {'card1-DP-1': 'disconnected', 'card1-DP-2': 'disconnected',
                     'card1-eDP-1': 'connected', 'card1-Writeback-1': 'unknown'},
        'enabled': {'card1-DP-1': 'disabled', 'card1-DP-2': 'disabled', 'card1-eDP-1': 'enabled'},
        'typec': {'port0': 'unknown', 'port1': 'unknown'}, 'attachments': [],
        'ucsi_sinks': {f'ucsi-source-psy-controller.{port}': '0' for port in (1, 2)},
        'firmware': {mode: {'fields': fields.copy(), 'boot_s': boot + 0.002, 'mono_s': mono + 0.002, 'read_s': 0.0002}
                     for mode in api['MODES']},
        'policy': {'board': 'microsoft,denali-oled', 'acwake': 'Y', 'gmu': 'adreno_gmu',
                   'gcc': '1', 'gpucc': '1', 'touch_sleep': 'off', 'touch_ready': True,
                   'wsa_wait': True, 'key_policy': True, 'pmic_key': 'enabled',
                   'wake': {k: 'disabled' for k in ('a600000.usb', 'a800000.usb', 'gpio-keys')}},
    }


def extend_sleep(rows, extra_s):
    for row in rows[4:]:
        for obj in [row, *row['firmware'].values(), *row.get('dp_runtime', {}).values(),
                    *(row['power'][name] for name in api['GAUGES'])]:
            obj['boot_s'] += extra_s
        for field in ('Last Exited At', 'Accumulated Duration'):
            row['firmware']['apss']['fields'][field] += round(api['TICKS_PER_S'] * extra_s)


def receipt():
    rows = [sample('settling', 40, 40, 38600000, 0), sample('before', 100, 100, 38400000, 0),
            {'MESSAGE': api['ENTRY'], '__MONOTONIC_TIMESTAMP': '110000000', '_BOOT_ID': 'thisboot',
             '__REALTIME_TIMESTAMP': '110000000'},
            {'MESSAGE': api['EXIT'], '__MONOTONIC_TIMESTAMP': '112900000', '_BOOT_ID': 'thisboot',
             '__REALTIME_TIMESTAMP': '1912900000'},
            sample('first-resume', 1913, 113, 38200000, 1),
            sample('resume-plus-30s', 1943, 143, 38100000, 1),
            sample('resume-plus-60s', 1973, 173, 38000000, 1)]
    for row in rows[4:]:
        apss = row['firmware']['apss']['fields']
        apss['Last Exited At'] = apss['Last Entered At'] + 1800 * api['TICKS_PER_S']
        apss['Accumulated Duration'] = 5000 + 1800 * api['TICKS_PER_S']
    return rows


def press_receipt(press_s=101.0):
    # Gen 52 journal shape: operator press, then the existing entry edge. Only the
    # press position varies; every other row is the plain receipt, so the
    # firmware and meter timing constraints stay exactly as tested.
    rows = receipt()
    rows.insert(2, {'MESSAGE': api['POWER_KEY'], 'kind': 'power-key', '_BOOT_ID': 'thisboot',
                    '__MONOTONIC_TIMESTAMP': str(int(press_s * 1e6)), '__REALTIME_TIMESTAMP': '0'})
    return rows


def dp2_receipt(orientation='normal', internal='enabled'):
    rows = receipt()
    for r in rows:
        if 'kind' in r:
            r.update(requested_topology='dp2-only', port1_power_role='[source] sink', attachments=['port1-partner'])
            r['typec']['port1'] = orientation
            r['displays']['card1-DP-2'] = 'connected'
            r['enabled'].update({'card1-DP-2': 'enabled', 'card1-eDP-1': internal})
    return rows


class BatteryCycle(unittest.TestCase):
    def test_power_key_press_splits_operator_from_transition(self):
        # Entry is at 110.0 s and the press at 101.0 s in this fixture.
        report = replay(press_receipt())
        self.assertAlmostEqual(report['before_to_press_s'], 1.0)
        self.assertAlmostEqual(report['press_to_entry_s'], 9.0)
        self.assertAlmostEqual(report['before_to_entry_s'], 10.0)
        self.assertEqual(report['os_sleep_s'], 1800)
        self.assertNotIn('power_key_operator_delay_over_60s', report['flags'])
        self.assertNotIn('press_to_entry_unexpected', report['flags'])
        # Without the row the old single interval is still reported.
        report = replay(receipt())
        self.assertNotIn('before_to_press_s', report)
        self.assertAlmostEqual(report['before_to_entry_s'], 10.0)

    def test_gen52_operator_and_transition_split_retains_awake_overhead(self):
        rows = press_receipt(157.627)
        rows[3]['__MONOTONIC_TIMESTAMP'] = '167215000'
        rows[4]['__MONOTONIC_TIMESTAMP'] = '170115000'
        for row in rows[5:]:
            for obj in [row, *row['firmware'].values(), *(row['power'][name] for name in api['GAUGES'])]:
                for field in ('mono_s', 'boot_s'):
                    obj[field] += 57.215
        result = replay(rows)
        self.assertAlmostEqual(result['before_to_press_s'], 57.627)
        self.assertAlmostEqual(result['press_to_entry_s'], 9.588)
        self.assertAlmostEqual(result['before_to_entry_s'], 67.215)
        self.assertIn('long_awake_boundary', result['flags'])
        self.assertEqual(result['gauges'], replay(rows[:2] + rows[3:])['gauges'])
        self.assertEqual(replay(rows), result)

    def test_power_key_row_must_be_inside_the_suspend_window(self):
        # The press must sit between the pre-suspend sample and PM entry.
        for press_s in (99.0, 111.0):
            with self.assertRaisesRegex(ValueError, 'power key press outside'):
                replay(press_receipt(press_s=press_s))
        rows = press_receipt()
        rows[2]['_BOOT_ID'] = 'other'
        with self.assertRaisesRegex(ValueError, 'power key press outside'):
            replay(rows)
        # A duplicate press row is not silently treated as the operator press.
        rows = press_receipt()
        rows.insert(3, dict(rows[2]))
        with self.assertRaises(ValueError):
            replay(rows)

    def test_long_operator_delay_is_flagged_not_hidden(self):
        # The Gen 52 bare night waited ~57.6 s before the press. Keep that
        # delay visible as its own number instead of folding it into awake.
        rows = receipt()
        rows[0]['mono_s'] -= 60
        rows[1]['mono_s'] -= 60
        rows[0]['boot_s'] -= 60
        rows[1]['boot_s'] -= 60
        for row in rows[:2]:
            for obj in [*row['firmware'].values(), *(row['power'][n] for n in api['GAUGES'])]:
                obj['boot_s'] -= 60
                obj['mono_s'] -= 60
        rows.insert(2, {'MESSAGE': api['POWER_KEY'], 'kind': 'power-key', '_BOOT_ID': 'thisboot',
                        '__MONOTONIC_TIMESTAMP': '101000000', '__REALTIME_TIMESTAMP': '0'})
        report = replay(rows)
        self.assertAlmostEqual(report['before_to_press_s'], 61.0)
        self.assertAlmostEqual(report['press_to_entry_s'], 9.0)
        self.assertIn('power_key_operator_delay_over_60s', report['flags'])
        self.assertNotIn('press_to_entry_unexpected', report['flags'])
        report = replay(press_receipt(press_s=108.0))
        self.assertIn('press_to_entry_unexpected', report['flags'])

    def test_paired(self):
        rows = receipt()
        self.assertEqual(stability(*rows[:2]), [])
        rows[3]['__REALTIME_TIMESTAMP'] = '10'  # journal wall-clock corrections do not alter elapsed time
        for key in ('boot_s', 'mono_s'):
            rows[4]['power'][api['GAUGES'][1]][key] += 0.125
        report = replay(rows)
        self.assertEqual(report['flags'], [])
        self.assertEqual(report['os_sleep_s'], 1800)
        self.assertEqual(report['awake_s'], 13)
        self.assertAlmostEqual(report['exit_to_first_s'], 0.1)
        self.assertAlmostEqual(report['gauges']['BAT1']['interval_mean_W'], 720 / 1813)
        self.assertAlmostEqual(report['gauges']['qcom-battmgr-bat']['interval_mean_W'], 720 / 1813.125)
        self.assertEqual(report['gauges']['BAT1']['drop_uWh'], 200000)
        self.assertAlmostEqual(report['firmware']['cxsd']['sample_fraction'], 1500 / 1813)
        self.assertEqual(len(report['follow_up']), 2)
        self.assertNotIn('passed', report)

    def test_awake_edges_bound_but_do_not_correct_residency(self):
        rows = receipt()
        # Reading this mode later and more slowly on resume must widen only its own envelope.
        final = rows[4]['firmware']['cxsd']
        final['read_s'] = 0.25
        for clock in ('mono_s', 'boot_s'):
            final[clock] += 0.5
        counters = replay(rows)['firmware']
        self.assertEqual(counters['cxsd']['duration_s'], 1500)
        self.assertAlmostEqual(counters['cxsd']['sample_fraction'], 1500 / 1813.5)
        self.assertEqual(counters['cxsd']['mean_completed_ms'], 1500000)
        self.assertEqual(counters['cxsd']['sleep_overlap_s'], {'awake_limit': 13.75, 'min': 1486.25, 'max': 1500})
        self.assertAlmostEqual(counters['ddr']['sleep_overlap_s']['min'], 1486.9998)
        self.assertEqual(counters['apss']['sleep_overlap_s']['max'], 1800)
        # The upper limit is one actual OS sleep, not accumulation in the whole sample window.
        for key in ('Last Exited At', 'Accumulated Duration'):
            final['fields'][key] += 304 * api['TICKS_PER_S']
        self.assertEqual(replay(rows)['firmware']['cxsd']['sleep_overlap_s']['max'], 1800)
        final['fields'] = rows[1]['firmware']['cxsd']['fields'].copy()
        unchanged = replay(rows)['firmware']['cxsd']
        self.assertEqual(unchanged['sleep_overlap_s']['min'], 0)
        self.assertEqual(unchanged['sleep_overlap_s']['max'], 0)
        self.assertNotIn('mean_completed_ms', unchanged)
        self.assertNotIn('last_vs_apss', unchanged)

    def test_last_firmware_edge_is_not_residency_or_the_wake_source(self):
        rows = receipt()
        reference = rows[4]['firmware']['apss']['fields']['Last Exited At']
        cx = rows[4]['firmware']['cxsd']['fields']
        cx.update({'Count': 7, 'Last Entered At': reference - 11514, 'Last Exited At': reference + 4317})
        result = replay(rows)['firmware']['cxsd']
        self.assertEqual(result['duration_s'], 1500)
        self.assertEqual(result['mean_completed_ms'], 750000)
        self.assertEqual(result['last_vs_apss'], {'entry_minus_apss_exit_ms': -11514 / 19200,
                                                'exit_minus_apss_exit_ms': 4317 / 19200,
                                                'last_overlap_ms': 11514 / 19200})
        cx['Last Entered At'] = reference + 1
        self.assertEqual(replay(rows)['firmware']['cxsd']['last_vs_apss']['last_overlap_ms'], 0)
        cx['Last Entered At'] = reference + 5000  # live-adjusted open read
        item = replay(rows)['firmware']['cxsd']
        for key in ('last_vs_apss', 'sleep_overlap_s', 'mean_completed_ms'):
            self.assertNotIn(key, item)

    def test_impossible_closed_interval_accounting(self):
        for count, extra in [(1, -1), (1, 1), (2, -1), (2, 901)]:
            rows = receipt()
            f = rows[4]['firmware']['ddr']['fields']
            f['Count'] = 5 + count
            f['Accumulated Duration'] += extra
            result = replay(rows)
            ddr = result['firmware']['ddr']
            self.assertEqual(ddr['status'], 'inconsistent_closed_duration')
            self.assertIn('unpaired:ddr', result['flags'])
            self.assertNotIn('sample_fraction', ddr)
            self.assertNotIn('sleep_overlap_s', ddr)
        f['Accumulated Duration'] -= 1  # 900 ticks: the complete gap before the last entry
        self.assertEqual(replay(rows)['firmware']['ddr']['status'], 'advanced')

    def test_firmware_fields_must_be_unsigned_integer_widths(self):
        for key, value in [('Count', 1 << 32), ('Count', True), ('Count', -1),
                           ('Last Exited At', 1 << 64), ('Accumulated Duration', 1.5)]:
            rows = receipt()
            rows[1]['firmware']['ddr']['fields'][key] = value
            self.assertIn('firmware:ddr', preflight(rows[1]))
            self.assertEqual(replay(rows)['firmware']['ddr']['status'], 'malformed_counter')

    def test_overlap_encloses_every_ten_slot_history(self):
        # Ten time slots, seven asleep. Try every distribution of residency
        # and all four placements of sleep, including intervals spanning both edges.
        ticks = api['TICKS_PER_S']
        a, b = {'firmware': {'ddr': {'mono_s': 0}}}, {'firmware': {'ddr': {'mono_s': 3, 'read_s': 0}}}
        for mask in range(1024):
            slots = [bool(mask & (1 << i)) for i in range(10)]
            ends = [i + 1 for i in range(10) if slots[i] and (i == 9 or not slots[i + 1])]
            starts = [i for i in range(10) if slots[i] and (i == 0 or not slots[i - 1])]
            old = {'Count': 1, 'Last Entered At': 0, 'Last Exited At': ticks, 'Accumulated Duration': ticks}
            new = old.copy()
            if starts:
                new.update({'Count': 1 + len(starts), 'Last Entered At': (1 + starts[-1]) * ticks,
                            'Last Exited At': (1 + ends[-1]) * ticks, 'Accumulated Duration': (1 + sum(slots)) * ticks})
            item = api['counter_pair']('ddr', old, new)
            self.assertEqual(item['status'], 'advanced' if starts else 'unchanged')
            item.update(sample_fraction=sum(slots) / 10, duration_s=sum(slots))
            for left in range(4):
                apss = {'Last Entered At': (1 + left) * ticks, 'Last Exited At': (8 + left) * ticks}
                api['add_sleep_bounds']({'apss': {'after': apss}, 'ddr': item}, a, b, 7)
                edges = item['sleep_overlap_s']
                self.assertTrue(edges['min'] <= sum(slots[left:left + 7]) <= edges['max'])
                if starts:
                    overlap = sum(starts[-1] <= k < ends[-1] for k in range(left, left + 7))
                    self.assertEqual(item['last_vs_apss']['last_overlap_ms'], 1000 * overlap)

    def test_impossible_overlap_despite_small_clock_skew(self):
        rows = receipt()
        f = rows[4]['firmware']['ddr']
        f['boot_s'] += 0.009  # inside per-read tolerance, but not enough awake time
        ticks = 1813 * api['TICKS_PER_S'] + 128000
        f['fields'].update({'Last Exited At': 1100 + ticks, 'Accumulated Duration': 5000 + ticks})
        with self.assertRaisesRegex(ValueError, 'exceeds sleep plus awake'):
            replay(rows)

    def test_slow_or_missing_preflight_timing_stops_before_ready(self):
        for section, key in [('power', 'BAT1'), ('firmware', 'apss')]:
            for bad in [None, -1, 2, float('nan')]:
                first, before = receipt()[:2]
                before[section][key]['read_s'] = bad
                self.assertTrue(stability(first, before))
                self.assertTrue(preflight(before))

    def test_read_must_finish_before_journal_entry(self):
        for section, key in [('power', 'BAT1'), ('firmware', 'apss')]:
            rows = receipt()
            rows[2]['__MONOTONIC_TIMESTAMP'] = '100200000'
            rows[1][section][key]['read_s'] = 0.3
            with self.assertRaisesRegex(ValueError, 'bracket'):
                replay(rows)

    def test_all_supplies_and_admission_floor(self):
        for name in api['INPUTS']:
            for state in ('1', None):
                r = receipt()[1]
                r['power'][name]['online'] = state
                self.assertTrue(preflight(r))
        for name in api['GAUGES']:
            for key, val in [('capacity', None), ('energy_now', '0'), ('status', 'Charging'),
                             ('energy_full', '0'), ('energy_now', '-1')]:
                r = receipt()[1]
                r['power'][name][key] = val
                self.assertTrue(preflight(r))
        for field, val in [('capacity', '91'), ('capacity', '74'), ('energy_now', '35999000')]:
            r = receipt()[1]
            r['power']['BAT1'][field] = val
            self.assertIn('BAT1:outside_screen_range', preflight(r))

    def test_ucsi_sinks_fail_closed_but_do_not_rewrite_old_evidence(self):
        for state in ('1', None, 'unexpected'):
            rows = receipt()
            rows[4]['ucsi_sinks']['ucsi-source-psy-controller.1'] = state
            self.assertIn('ucsi_sink_online_or_unknown', preflight(rows[4]))
            report = replay(rows)
            self.assertFalse(report['gauges'])
            self.assertIn('first-resume:ucsi_sink_online_or_unknown', report['flags'])
        rows = receipt()
        rows[1]['ucsi_sinks'].popitem()
        self.assertIn('ucsi_sink_online_or_unknown', stability(*rows[:2]))
        rows = receipt()
        del rows[4]['ucsi_sinks']
        self.assertFalse(replay(rows)['gauges'])
        rows = receipt()
        rows[5]['ucsi_sinks'] = {}
        self.assertIn('resume-plus-30s:ucsi_sink_online_or_unknown', replay(rows)['flags'])

    def test_percent_grid_is_not_the_displayed_percent_or_a_correction(self):
        grid = api['percent_grid']
        got = grid({'energy_now': '47608000', 'energy_full': '48580000', 'capacity': '97'})
        self.assertEqual(got, {'nearest_pct': 98, 'residual_uWh': -400, 'matches': True, 'one_pct_uWh': 485800})
        self.assertFalse(grid({'energy_now': '19050000', 'energy_full': '48580000'})['matches'])
        self.assertTrue(grid({'energy_now': '38404000', 'energy_full': '48005000'})['matches'])
        self.assertTrue(grid({'energy_now': '36008000', 'energy_full': '48010000'})['matches'])
        self.assertFalse(grid({'energy_now': '36009000', 'energy_full': '48010000'})['matches'])
        self.assertIsNone(grid({'energy_now': '48000000', 'energy_full': '0'}))
        self.assertIsNone(grid({'energy_now': '48000001', 'energy_full': '48110000'}))

    def test_one_step_at_legacy_bare_window_is_not_fine_resolution(self):
        rows = receipt()
        pmic = 'qcom-battmgr-bat'
        for row, sam, energy in ((rows[0], 41700000, 41856000), (rows[1], 41500000, 41856000),
                                 (rows[4], 41280000, 41375000)):
            for key, now in [('BAT1', sam), (pmic, energy)]:
                row['power'][key].update(energy_now=str(now), energy_full='48110000', capacity=str(now // 481100))
        extend_sleep(rows, 49.32)
        for row in rows[4:]:
            row['power']['BAT1']['energy_full'] = row['power'][pmic]['energy_full'] = '48110000'
        report = replay(rows)
        self.assertEqual(report['gauges']['BAT1']['drop_uWh'], 220000)
        self.assertNotIn('percent_grid_fit', report['gauges']['BAT1'])
        fit = report['gauges'][pmic]['percent_grid_fit']
        self.assertEqual(fit['steps'], 1)
        self.assertAlmostEqual(fit['one_step_equivalent_W'], 481100 * 0.0036 / 1862.32)
        self.assertAlmostEqual(report['gauges'][pmic]['interval_mean_W'], 481000 * 0.0036 / 1862.32)
        self.assertIn(pmic + ':at_most_one_grid_step', report['flags'])
        rows[4]['power'][pmic].update(energy_now='41856000')
        report = replay(rows)
        self.assertEqual(report['gauges'][pmic]['percent_grid_fit']['steps'], 0)
        self.assertNotIn('interval_mean_W', report['gauges'][pmic])
        rows[4]['power'][pmic].update(energy_now='41280000', energy_full='48000000')
        self.assertNotIn('percent_grid_fit', replay(rows)['gauges'][pmic])

    def test_require_bare_and_complete(self):
        for key, val in [('typec', {}), ('attachments', ['port0-partner']),
                         ('usb', {}), ('displays', {})]:
            self.assertTrue(preflight({**receipt()[1], key: val}))
        for key, item, val in [('usb', '3-1', ['0781', '557d']), ('usb', 'usb3', ['1d6b', None]),
                               ('displays', 'card1-eDP-1', 'unknown'), ('displays', 'card1-DP-2', 'connected'),
                               ('enabled', 'card1-DP-1', 'enabled'), ('typec', 'port1', 'normal')]:
            r = receipt()[1]
            r[key][item] = val
            self.assertTrue(preflight(r))

    def test_dp2_is_a_separate_requested_profile_not_a_bare_sample(self):
        for direction in ('normal', 'reverse'):
            for internal in ('enabled', 'disabled'):
                rows = dp2_receipt(direction, internal)
                self.assertFalse(api['bare'](rows[0]))
                self.assertIn('not_bare_or_incomplete_inventory', preflight(rows[0]))
                self.assertFalse(stability(*rows[:2], dp2_only=True))
                report = replay(rows)
                self.assertEqual(report['requested_topology'], 'dp2-only')
                self.assertEqual(report['flags'], [])
        self.assertNotIn('requested_topology', replay(receipt()))
        self.assertIn('not_dp2_only_or_incomplete_inventory', preflight(receipt()[0], dp2_only=True))
        with self.assertRaisesRegex(ValueError, 'unpaired topology'):
            replay(dp2_receipt()[1:])
        for i in (0, 1, 4, 5, 6):
            rows = dp2_receipt()
            del rows[i]['requested_topology']
            with self.assertRaisesRegex(ValueError, 'mixed'):
                replay(rows)
        with (patch.object(sys, 'argv', ['test', '--dp2-only', '--replay', 'unused']),
              redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as rc):
            api['main']()
        self.assertEqual(rc.exception.code, 2)

    def test_dp2_requires_one_active_upper_port_and_no_other_loads(self):
        for k, v in [('port1_power_role', None), ('port1_power_role', 'source [sink]'),
                     ('attachments', ['port0-partner']), ('attachments', []),
                     ('attachments', ['port0-partner', 'port1-partner']),
                     ('attachments', ['port1-cable', 'port1-partner']),
                     ('typec', {'port0': 'normal', 'port1': 'normal'}),
                     ('typec', {'port0': 'unknown', 'port1': 'unknown'}),
                     ('requested_topology', 'bare')]:
            r = dp2_receipt()[0]
            r[k] = v
            self.assertTrue(preflight(r, dp2_only=True), (k, v))
        for section, key, val in [('displays', 'card1-DP-1', 'connected'), ('enabled', 'card1-DP-2', 'disabled'),
                                  ('displays', 'card1-DP-2', 'unknown'), ('displays', 'card1-eDP-1', 'disconnected'),
                                  ('usb', '3-1', ['0781', '557d']), ('usb', '1-1', ['0b05', '1ace']),
                                  ('usb', 'usb3', ['1d6b', None]), ('ucsi_sinks', 'ucsi-source-psy-controller.2', '1'),
                                  ('power', 'ADP1', {'online': '1'})]:
            r = dp2_receipt()[0]
            r[section][key] = val
            self.assertTrue(preflight(r, dp2_only=True), (section, key, val))
        for dp2 in (False, True):
            r = (dp2_receipt if dp2 else receipt)()[0]
            for key in ('displays', 'enabled'):
                r[key]['card2-DP-1'] = r[key].pop('card1-DP-1')
            self.assertTrue(preflight(r, dp2_only=dp2))
            r = (dp2_receipt if dp2 else receipt)()[0]
            r['displays']['card1-HDMI-A-1'] = 'connected'
            self.assertTrue(preflight(r, dp2_only=dp2))

    def test_dp2_changes_are_not_hidden_by_reconnection(self):
        for key, field, value in [('typec', 'port1', 'reverse'), ('enabled', 'card1-eDP-1', 'disabled')]:
            rows = dp2_receipt()
            rows[1][key][field] = value
            self.assertIn('not_one_stable_awake_minute', stability(*rows[:2], dp2_only=True))
        rows = dp2_receipt()
        rows[4]['enabled']['card1-DP-2'] = 'disabled'
        flags = replay(rows)['flags']
        for flag in ('not_verified_dp2_only', 'enabled:changed', 'resume-plus-30s:topology_changed'):
            self.assertIn(flag, flags)
        rows = dp2_receipt()
        rows[6]['port1_power_role'] = None
        self.assertIn('resume-plus-60s:topology_changed', replay(rows)['flags'])
        rows = dp2_receipt()
        rows[4]['ucsi_sinks']['ucsi-source-psy-controller.2'] = '1'
        self.assertFalse(replay(rows)['gauges'])

    def test_dp_only_reads_bound_external_controller_accounting(self):
        with (tempfile.TemporaryDirectory() as tmp, patch('time.monotonic', return_value=50.002),
              patch.dict(api['dp_pm'].__globals__, SYS=Path(tmp), clock=lambda: {'boot_s': 50, 'mono_s': 50})):
            root = Path(tmp)
            platform = root / 'bus/platform'
            driver = platform / 'drivers/msm-dp-display'
            driver.mkdir(parents=True)
            (platform / 'devices').mkdir()
            self.assertEqual(api['dp_pm'](), (dict.fromkeys(DP_CONTROL), dict.fromkeys(DP_CONTROL)))
            reads = Mock(wraps=api['read'])
            paths = set()
            for addr in (*DP_CONTROL, 'aea0000'):
                dev = root / 'devices/platform/soc@0/ae00000.display-subsystem' / f'{addr}.displayport-controller'
                node = root / 'firmware/devicetree/base/soc@0/display-subsystem@ae00000' / f'displayport-controller@{addr}'
                (dev / 'power').mkdir(parents=True)
                node.mkdir(parents=True)
                (node / 'compatible').write_bytes(b'qcom,x1e80100-dp\0')
                (dev / 'of_node').symlink_to(node)
                (dev / 'driver').symlink_to(driver)
                alias = platform / 'devices' / dev.name
                alias.symlink_to(dev)
                if addr not in DP_CONTROL:
                    continue
                selected = dev, node, alias
                for name, val in {'control': 'auto', 'runtime_active_time': '399', 'runtime_suspended_time': '30566',
                                  'runtime_status': 'suspended'}.items():
                    path = dev / 'power' / name
                    path.write_text(val + '\n')
                    paths.add(path)
            with patch.dict(api['dp_pm'].__globals__, read=reads):
                controls, samples = api['dp_pm']()
            self.assertEqual({c.args[0] for c in reads.call_args_list}, paths)
            self.assertEqual(reads.call_count, 8)
            self.assertEqual(controls, DP_CONTROL)
            self.assertEqual(samples['ae90000']['active_ms'], 399)
            self.assertEqual(samples['ae98000']['suspended_ms'], 30566)
            with patch.dict(api['snapshot'].__globals__, policy=dict, read=lambda p: reads(p) if root in p.parents else None):
                result = api['snapshot']('check')
                self.assertEqual(result['policy']['dp_control'], DP_CONTROL)
                self.assertEqual(result['dp_runtime']['ae98000']['status'], 'suspended')
                self.assertTrue(api['timely'](result, result['dp_runtime']['ae90000']))
            dev, node, alias = selected
            for link in (dev / 'driver', dev / 'of_node', alias):
                dest = link.readlink()
                link.unlink()
                link.symlink_to(root)
                self.assertIsNone(api['dp_pm']()[0]['ae98000'])
                link.unlink()
                link.symlink_to(dest)
            (dev / 'power/runtime_status').write_text('private')
            (dev / 'power/runtime_suspended_time').write_text('-3')
            (dev / 'power/runtime_active_time').unlink()
            controls, samples = api['dp_pm']()
            self.assertEqual(controls, DP_CONTROL)
            for key in ('status', 'suspended_ms', 'active_ms'):
                self.assertIsNone(samples['ae98000'][key])
            (node / 'compatible').write_bytes(b'qcom,x1e80100-dp-extra\0')
            self.assertIsNone(api['dp_pm']()[1]['ae98000'])

    def test_dp_deltas_only_for_adjacent_awake_snapshots(self):
        for make in (receipt, dp2_receipt):
            rows = make()
            old = replay(rows)
            self.assertNotIn('dp_awake', old)
            for row in [*rows[:2], *rows[-3:]]:
                add_dp_pm(row)
            # No assertion that a disconnected card has to be runtime suspended.
            rows[1]['dp_runtime']['ae98000']['status'] = 'suspending'
            report = replay(rows)
            self.assertEqual(report.pop('dp_control_before'), DP_CONTROL)
            pairs = report.pop('dp_awake')
            self.assertEqual(report, old)
            self.assertEqual(list(pairs), ['settling_to_before', 'first-resume_to_resume-plus-30s',
                                           'resume-plus-30s_to_resume-plus-60s'])
            before = pairs['settling_to_before']
            self.assertEqual(before['ae98000']['active_delta_ms'], 60000)
            self.assertEqual(before['ae98000']['status'], ['active', 'suspending'])
            self.assertEqual(before['ae90000']['active_delta_ms'], 0)
            self.assertEqual(before['ae90000']['suspended_delta_ms'], 60000)
            self.assertAlmostEqual(before['ae90000']['elapsed_ms_range'][0], 59998)
            self.assertAlmostEqual(before['ae90000']['elapsed_ms_range'][1], 60002)
            for item in list(pairs.values())[1:]:
                self.assertEqual(item['ae98000']['active_delta_ms'], 30000)
                self.assertEqual(item['ae98000']['suspended_delta_ms'], 0)
            self.assertIsNone(api['dp_awake'](rows[1], rows[4], 'ae90000'))
            for change in ({'boot_id': 'other'}, {'counters': {}}, {'attachments': ['new']}, {'boot_s': 101}):
                self.assertIsNone(api['dp_awake'](rows[0], rows[1] | change, 'ae90000'))
            # Separate millisecond floors can add almost 2 ms; more is not
            # credible, while disabled accounting need not fill the interval.
            with patch.dict(rows[1]['dp_runtime']['ae98000'], active_ms=98500, suspended_ms=100):
                item = replay(rows)['dp_awake']['settling_to_before']['ae98000']
                self.assertEqual(item['active_delta_ms'] + item['suspended_delta_ms'], 59100)

    def test_dp_inconsistent_missing_and_error_evidence(self):
        rows = receipt()
        for row in [*rows[:2], *rows[-3:]]:
            add_dp_pm(row)
        host = 'ae98000'
        for control in (None, {}, DP_CONTROL | {host: 'bad'}, DP_CONTROL | {'extra': 'auto'}):
            with patch.dict(rows[1]['policy'], dp_control=control):
                self.assertIn('policy:dp_control', preflight(rows[1]))
        with patch.dict(rows[0]['policy']['dp_control'], ae90000='on'):
            self.assertIn('not_one_stable_awake_minute', stability(*rows[:2]))
        sample = rows[1]['dp_runtime'][host]
        for change in ({'active_ms': -1}, {'active_ms': 10}, {'active_ms': True}, {'active_ms': 2 ** 64},
                       {'suspended_ms': 10}, {'suspended_ms': '0'}, {'active_ms': None},
                       {'read_s': -1}, {'read_s': 1.1}, {'mono_s': float('nan')}, {'boot_s': 100.15},
                       {'mono_s': 104, 'boot_s': 104}, {'read_s': False}):
            with patch.dict(sample, change):
                self.assertIsNone(replay(rows)['dp_awake']['settling_to_before'][host], change)
        with patch.dict(sample, status='error'):
            self.assertEqual(replay(rows)['flags'], ['before:dp_runtime_error'])
        with patch.dict(sample, status='private'):
            self.assertNotIn('private', json.dumps(replay(rows)))
        with patch.dict(rows[5], dp_runtime=None):
            report = replay(rows)
            self.assertIsNone(report['dp_awake']['first-resume_to_resume-plus-30s'][host])
            self.assertIsNone(report['dp_awake']['resume-plus-30s_to_resume-plus-60s'][host])
            self.assertEqual(report['flags'], [])
        for row in rows[-3:]:
            with patch.dict(row['policy'], dp_control={}):
                self.assertIn(row['kind'] + ':dp_control_changed_or_missing', replay(rows)['flags'])

    def test_usb_bound_chains_only_and_no_peripheral_pm_reads(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(api['usb_pm'].__globals__, SYS=Path(tmp)):
            root = Path(tmp)
            row = receipt()[0]
            add_usb_pm(row)
            # The review itself can take place on AC with an accessory.
            row['usb']['1-1'] = ['0781', '557d']
            expected = row['policy']['usb_pm'], row['usb_runtime_status']
            read_paths = set()

            def bind(dev, bus, driver, control):
                name = dev.name
                (dev / 'power').mkdir(parents=True)
                target = root / 'bus' / bus / 'drivers' / driver
                target.mkdir(parents=True, exist_ok=True)
                (dev / 'driver').symlink_to(target)
                if driver != 'xhci-hcd':
                    link = root / 'bus' / bus / 'devices' / name
                    link.parent.mkdir(parents=True, exist_ok=True)
                    link.symlink_to(dev)
                fields = {'control': control, 'runtime_status': expected[1][name]}
                if driver != 'dwc3-qcom':
                    fields['wakeup'] = 'disabled'
                for key, val in fields.items():
                    p = dev / 'power' / key
                    p.write_text(val + '\n')
                    read_paths.add(p)

            self.assertEqual(api['usb_pm'](row['usb']), (None, None))
            for host, chain in expected[0].items():
                dwc = root / 'devices/platform/soc@0' / host
                bind(dwc, 'platform', 'dwc3-qcom', 'on')
                xhci = dwc / chain['xhci']['node']
                bind(xhci, 'platform', 'xhci-hcd', 'on')
                for role in ('usb2', 'usb3'):
                    dev = xhci / chain[role]['node']
                    bind(dev, 'usb', 'usb', 'auto')
                    for attr, value in zip(('idVendor', 'idProduct'), row['usb'][dev.name], strict=True):
                        (dev / attr).write_text(value + '\n')
            (xhci / 'usb1/1-1/power').mkdir(parents=True)
            reads = Mock(wraps=api['read'])
            with patch.dict(api['usb_pm'].__globals__, read=reads):
                self.assertEqual(api['usb_pm'](row['usb']), expected)
            self.assertEqual(reads.call_count, len(read_paths))
            self.assertEqual({c.args[0] for c in reads.call_args_list}, read_paths)
            self.assertTrue(api['known_usb_pm'](row))
            with patch.dict(api['snapshot'].__globals__, policy=lambda: {'wake': row['policy']['wake']},
                            read=lambda p: reads(p) if root in p.parents else None,
                            clock=lambda: {'boot_s': 0, 'mono_s': 0}):
                actual = api['snapshot']('check')
                self.assertEqual(actual['policy']['usb_pm'], expected[0])
                self.assertEqual(actual['usb_runtime_status'], expected[1])
            for change in ({'usb1': None}, {'usb1': ['1d6b', '0003']}):
                self.assertEqual(api['usb_pm'](row['usb'] | change), (None, None))
            (dev / 'power/runtime_status').write_text('unexpected')
            (dev / 'power/wakeup').unlink()
            settings, runtime = api['usb_pm'](row['usb'])
            self.assertIsNone(runtime[dev.name])
            self.assertIsNone(settings[host]['usb3']['wakeup'])
            self.assertFalse(api['known_usb_pm'](row | {'policy': row['policy'] | {'usb_pm': settings}}))
            extra = dwc / 'xhci-hcd.12.auto'
            extra.mkdir()
            self.assertEqual(api['usb_pm'](row['usb']), (None, None))
            extra.rmdir()
            for path in (dwc / 'driver', xhci / 'driver', dev / 'driver', root / 'bus/usb/devices/usb1'):
                original = path.readlink()
                path.unlink()
                path.symlink_to(root)
                self.assertEqual(api['usb_pm'](row['usb']), (None, None))
                path.unlink()
                path.symlink_to(original)

    def test_usb_policy_not_runtime_state_is_stable(self):
        rows = receipt()
        self.assertNotIn('usb_pm_before', replay(rows))
        for row in [*rows[:2], *rows[-3:]]:
            add_usb_pm(row)
        host = 'a800000.usb'
        rows[1]['usb_runtime_status']['usb1'] = 'active'
        rows[4]['usb_runtime_status']['usb1'] = 'resuming'
        report = replay(rows)
        self.assertEqual(report['flags'], [])
        self.assertEqual(report['usb_pm_before'], usb_settings())
        self.assertEqual(report['usb_runtime_status']['first-resume']['usb1'], 'resuming')
        for row in rows[-3:]:
            with patch.dict(row['policy']['usb_pm'][host]['usb2'], wakeup='enabled'):
                self.assertEqual(replay(rows)['flags'], [row['kind'] + ':usb_pm_changed_or_missing'])
            with patch.dict(row['policy'], usb_pm=None):
                self.assertIn(row['kind'] + ':usb_pm_changed_or_missing', replay(rows)['flags'])
        with patch.dict(rows[1]['policy']['wake'], {'gpio-keys': None}):
            self.assertIn('policy:usb_pm', preflight(rows[1]))
        with patch.dict(rows[4]['usb_runtime_status'], other='active'):
            self.assertIsNone(replay(rows)['usb_runtime_status']['first-resume'])
        with patch.dict(rows[4]['usb_runtime_status'], usb1='error'):
            self.assertEqual(replay(rows)['flags'], ['first-resume:usb_runtime_error'])
        pm = rows[1]['policy']['usb_pm']
        with patch.dict(pm[host], control='auto'):
            self.assertIn('not_one_stable_awake_minute', stability(*rows[:2]))
        for target, change in [(pm, {'extra': {}}), (pm, {host: None}), (pm[host], {'control': ''}),
                               (pm[host]['usb2'], {'node': 'usb3'}), (pm[host]['usb3'], {'node': 'usb1'}),
                               (pm[host]['usb2'], {'node': '1-1'}), (pm[host]['xhci'], {'node': 'xhci-hcd.4.auto'}),
                               (pm[host]['xhci'], {'wakeup': None}), (pm[host]['usb3'], {'control': 'enabled'}),
                               (pm[host]['usb3'], {'runtime_status': 'suspended'})]:
            with patch.dict(target, change):
                self.assertIn('policy:usb_pm', preflight(rows[1]))

    def test_pcie_permissions_are_for_the_bound_direct_pairs_only(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(api['policy'].__globals__, SYS=Path(tmp)):
            soc = Path(tmp) / 'devices/platform/soc@0'
            self.assertEqual(api['pcie_wake'](), dict.fromkeys(PCIE_WAKE))
            for role, host, domain, driver in [('nvme', '1bf8000', '0006', 'nvme'),
                                                ('wlan', '1c08000', '0004', 'ath12k_wifi7_pci')]:
                port = soc / (host + '.pcie') / f'pci{domain}:00' / f'{domain}:00:00.0'
                end = port / f'{domain}:01:00.0'
                for key, dev, binding in [(role + '_port', port, 'pcieport'), (role, end, driver)]:
                    (dev / 'power').mkdir(parents=True)
                    (dev / 'power/wakeup').write_text(PCIE_WAKE[key] + '\n')
                    (dev / 'driver').symlink_to('../../drivers/' + binding)
            with patch.object(subprocess, 'check_output', return_value=''):
                self.assertEqual(api['policy']()['pcie_wake'], PCIE_WAKE)
            (end / 'driver').unlink()
            (end / 'driver').symlink_to('../../drivers/nvme')
            (port / 'power/wakeup').write_text('unknown')
            self.assertEqual(api['pcie_wake'](), PCIE_WAKE | {'wlan_port': None, 'wlan': None})

    def test_pcie_legacy_missing_unknown_and_changed_reads(self):
        rows = receipt()
        self.assertNotIn('pcie_wake_before', replay(rows))
        for row in [*rows[:2], *rows[-3:]]:
            row['policy']['pcie_wake'] = PCIE_WAKE.copy()
        self.assertEqual(replay(rows)['pcie_wake_before'], PCIE_WAKE)
        self.assertFalse(replay(rows)['flags'])
        for invalid in (None, {}, PCIE_WAKE | {'other': 'enabled'}, PCIE_WAKE | {'nvme': None},
                        PCIE_WAKE | {'wlan': 'unknown'}, PCIE_WAKE | {'nvme_port': ''}):
            with patch.dict(rows[1]['policy'], pcie_wake=invalid):
                self.assertIn('policy:pcie_wake', preflight(rows[1]))
        with patch.dict(rows[1]['policy']['pcie_wake'], wlan_port='enabled'):
            self.assertIn('not_one_stable_awake_minute', stability(*rows[:2]))
        for row in rows[-3:]:
            with patch.dict(row['policy'], pcie_wake=PCIE_WAKE | {'nvme_port': 'disabled'}):
                self.assertEqual(replay(rows)['flags'], [row['kind'] + ':pcie_wake_changed_or_missing'])
            with patch.dict(row['policy'], clear=True):
                self.assertIn(row['kind'] + ':pcie_wake_changed_or_missing', replay(rows)['flags'])

    def test_real_boot_and_policy_not_suffix_only(self):
        for key, value in [('kernel', '7.4.0-rc4-Surface-ACWake'), ('boot_id', ''),
                           ('booted', '/nix/store/stale'), ('pm_test', 'none [devices]'),
                           ('mem_sleep', '[s2idle] deep')]:
            self.assertTrue(preflight({**receipt()[1], key: value}))
        for name in receipt()[1]['policy'].keys() - {'wake'}:
            r = receipt()[1]
            del r['policy'][name]
            self.assertIn('policy:' + name, preflight(r))
        for mode in api['MODES']:
            r = receipt()[1]
            del r['firmware'][mode]['fields']['Last Exited At']
            self.assertTrue(preflight(r))

    def test_stable_before_pair(self):
        for value in ('37700000', '38610000'):
            a, b = receipt()[:2]
            b['power']['BAT1']['energy_now'] = value
            self.assertIn('BAT1:unstable_start', stability(a, b))
        a, b = receipt()[:2]
        a['power']['qcom-battmgr-bat']['energy_now'] = b['power']['qcom-battmgr-bat']['energy_now']
        self.assertEqual(stability(a, b), [])
        a['power']['BAT1']['energy_now'] = b['power']['BAT1']['energy_now']
        self.assertIn('BAT1:no_awake_decrement', stability(a, b))
        a, b = receipt()[:2]
        b['power']['BAT1']['energy_full'] = '47900000'
        self.assertIn('BAT1:unstable_start', stability(a, b))
        for key, value in [('boot_id', 'other'), ('mono_s', 90), ('counters', {'success': '1', 'fail': '0'})]:
            a, b = receipt()[:2]
            if key == 'mono_s':  # one intervening sleep, but both snapshots internally well-timed
                for entry in [*b['firmware'].values(), *(b['power'][k] for k in api['GAUGES'])]:
                    entry[key] += value - b[key]
            b[key] = value
            self.assertIn('not_one_stable_awake_minute', stability(a, b))

    def test_preflight_counter_reset_and_active_apss_are_not_a_clean_baseline(self):
        for key, value in [('Count', 4), ('Last Entered At', 99), ('Last Exited At', 199),
                           ('Accumulated Duration', 0), ('Last Entered At', 201)]:
            a, b = receipt()[:2]
            b['firmware']['apss']['fields'][key] = value
            self.assertIn('unstable_counter:apss', stability(a, b))
        a, b = receipt()[:2]
        b['firmware']['adsp']['fields']['Last Entered At'] = 201
        self.assertEqual(stability(a, b), [])  # open ADSP, not a counter reset
        b['policy']['wake']['gpio-keys'] = 'enabled'
        self.assertIn('not_one_stable_awake_minute', stability(a, b))

    def test_legacy_missing_counter_baseline_and_gauge_disagreement(self):
        rows = receipt()[1:-1]
        for row in (rows[0], rows[3], rows[4]):
            for k in ('policy', 'typec', 'attachments', 'irq_actions', 'firmware', 'ucsi_sinks'):
                del row[k]
            for name in api['GAUGES']:
                for field in ('boot_s', 'mono_s'):
                    del row['power'][name][field]
        rows[0]['power']['qcom-battmgr-bat'].update(energy_now='47144000', capacity='98')
        report = replay(rows)
        self.assertEqual(report['pmic_minus_sam_uWh'], [8744000, 0])
        self.assertEqual(report['gauges']['BAT1']['drop_uWh'], 200000)
        self.assertEqual(report['gauges']['qcom-battmgr-bat']['drop_uWh'], 8944000)
        for flag in ('unpaired:cxsd', 'before:meter_gap_over_2pct', 'power_key_not_verified',
                     'no_settling_pair', 'no_ucsi_input_evidence', 'not_verified_bare', 'incomplete_follow_up'):
            self.assertIn(flag, report['flags'])
        self.assertEqual(report['firmware']['cxsd'], {'status': 'missing'})

    def test_counter_rollback_live_adjustment_and_impossible_duration(self):
        for k, v in [('Count', 4), ('Last Entered At', 100), ('Last Entered At', 1600 * api['TICKS_PER_S']),
                     ('Accumulated Duration', 2000 * api['TICKS_PER_S'])]:
            rows = receipt()
            rows[4]['firmware']['ddr']['fields'][k] = v
            report = replay(rows)
            self.assertIn('unpaired:ddr', report['flags'])
            self.assertNotIn('sample_fraction', report['firmware']['ddr'])
        rows = receipt()
        rows[4]['firmware']['ddr']['fields'] = rows[1]['firmware']['ddr']['fields'].copy()
        self.assertEqual(replay(rows)['firmware']['ddr']['sample_fraction'], 0)

    def test_apss_accumulated_and_last_entry_are_not_cycle_counts(self):
        # Dec 10 archived bare screen: actual APSS fields and Linux clock delta.
        first = {'Count': 152, 'Last Entered At': 226792165883, 'Last Exited At': 239885615171,
                 'Accumulated Duration': 29658049976}
        last = {'Count': 156, 'Last Entered At': 242576750967, 'Last Exited At': 278079690563,
                'Accumulated Duration': 65161958833}
        # Only the raw counters and elapsed sleep are historical. Per-read
        # timestamps in this fixture are synthetic, not a residency estimate.
        rows = receipt()
        extend_sleep(rows, 49.123265232)
        for row, fields in ((rows[1], first), (rows[4], last)):
            row['firmware']['apss']['fields'] = fields
        report = replay(rows)
        self.assertEqual(report['firmware']['apss']['count_delta'], 4)
        self.assertEqual(report['firmware']['apss']['duration_ticks_delta'], 35503908857)
        self.assertAlmostEqual(report['apss_alignment']['last_closed_s'], 35502939596 / 19_200_000)
        self.assertAlmostEqual(report['apss_alignment']['accumulated_minus_os_sleep_s'],
                               35503908857 / 19_200_000 - 1849.123265232)
        self.assertNotIn('apss_sleep_mismatch', report['flags'])

    def test_unusable_apss_is_not_an_os_sleep_estimate(self):
        rows = receipt()
        new = rows[4]['firmware']['apss']['fields']
        new['Last Entered At'] += 5 * api['TICKS_PER_S']
        new['Accumulated Duration'] -= 5 * api['TICKS_PER_S']
        report = replay(rows)
        self.assertEqual(report['os_sleep_s'], 1800)
        self.assertEqual(report['apss_alignment']['last_minus_os_sleep_s'], -5)
        self.assertIn('apss_sleep_mismatch', report['flags'])
        self.assertNotIn('sleep_overlap_s', report['firmware']['cxsd'])
        self.assertNotIn('last_vs_apss', report['firmware']['cxsd'])
        new['Last Entered At'] = 150  # older than the previous closed exit (200)
        report = replay(rows)
        self.assertEqual(report['firmware']['apss']['status'], 'stale_or_reset_edges')
        self.assertIsNone(report['apss_alignment'])
        self.assertIn('no_apss_cross_check', report['flags'])
        rows[4]['firmware']['apss']['fields'] = rows[1]['firmware']['apss']['fields'].copy()
        self.assertIsNone(replay(rows)['apss_alignment'])

    def test_no_watts_on_recharge_plateau_invalid_or_changed_reference(self):
        for key, val in [('energy_now', None), ('energy_now', '38400000'), ('energy_now', '38500000'),
                         ('energy_full', '47100000'), ('status', 'Charging')]:
            rows = receipt()
            rows[4]['power']['BAT1'][key] = val
            self.assertNotIn('interval_mean_W', replay(rows)['gauges'].get('BAT1', {}))
        rows = receipt()
        rows[4]['power']['qcom-battmgr-wls']['online'] = '1'
        self.assertFalse(replay(rows)['gauges'])

    def test_followup_kept_out_of_window(self):
        rows = receipt()
        rows[5]['power']['ADP1']['online'] = '1'
        rows[4]['irq_actions'] = 'gpio_keys'
        rows[4]['attachments'] = ['port0-partner']
        report = replay(rows)
        self.assertIn('power_key_not_verified', report['flags'])
        self.assertIn('attachments:changed', report['flags'])
        self.assertIn('resume-plus-30s:ADP1:not_offline', report['flags'])
        self.assertEqual(report['gauges']['BAT1']['drop_uWh'], 200000)

    def test_partial_or_slow_followup_preserves_primary_window(self):
        rows = press_receipt()
        expected = replay(rows)['gauges']
        for truncated in (rows[:-2], rows[:-1]):
            report = replay(truncated)
            self.assertIn('incomplete_follow_up', report['flags'])
            self.assertEqual(report['gauges'], expected)
        rows[-1]['power']['BAT1']['read_s'] = 2.0
        report = replay(rows)
        self.assertIn('resume-plus-60s:BAT1:mistimed', report['flags'])
        self.assertEqual(report['gauges'], expected)

    def test_only_one_matching_cycle(self):
        for index, field, val in [(2, 'MESSAGE', 'PM: suspend entry (s2idle)'), (3, '_BOOT_ID', 'other'),
                                  (3, '__MONOTONIC_TIMESTAMP', '115000000'), (1, 'boot_id', 'other'),
                                  (4, 'current', '/nix/store/other'), (4, 'boot_s', 110),
                                  (4, 'counters', {'success': '2', 'fail': '0'}),
                                  (4, 'counters', {'success': '1', 'fail': '1'}), (6, 'boot_s', 2050)]:
            rows = receipt()
            rows[index][field] = val
            with self.assertRaises(ValueError):
                replay(rows)
        rows = receipt()
        for sequence in (rows[:4], rows[:3] + rows[2:], rows + rows[1:], rows + rows[-1:]):
            with self.assertRaises(ValueError):
                replay(sequence)

    def test_stale_timestamps_are_not_used(self):
        for section, key, field, val in [('power', 'BAT1', 'read_s', 3),
                                         ('power', 'qcom-battmgr-bat', 'boot_s', 3300),
                                         ('firmware', 'cxsd', 'mono_s', 112)]:
            rows = receipt()
            rows[4][section][key][field] = val
            with self.assertRaisesRegex(ValueError, 'mistimed'):
                replay(rows)

    def test_invalid_check_does_not_start_follow_or_sleep(self):
        r = receipt()[0]
        r['power']['qcom-battmgr-ac']['online'] = '1'
        with patch.dict(api['observe'].__globals__, snapshot=Mock(return_value=r)), \
                patch('os.fsync'), patch('time.sleep') as wait, patch('subprocess.Popen') as journal, \
                self.assertRaisesRegex(ValueError, 'not_offline'):
            api['observe'](Mock())
        journal.assert_not_called()
        wait.assert_not_called()

    def test_journal_same_chunk_sources_and_interleaved_wake_press(self):
        press, entry, exit_ = press_receipt()[2:5]
        logind = dict(press, _TRANSPORT='journal', _SYSTEMD_UNIT='systemd-logind.service',
                      MESSAGE_ID='b72ea4a2881545a0b50e200e55b9b071')
        wake = dict(logind, __MONOTONIC_TIMESTAMP='112800000')
        kernel = {'_TRANSPORT': 'kernel', 'SYSLOG_FACILITY': '0'}
        rows = [logind, entry | kernel, wake, exit_ | kernel]
        r, w = os.pipe()
        with os.fdopen(r, 'rb') as stream:
            with os.fdopen(w, 'wb') as out:
                out.write(b''.join((json.dumps(row) + '\n').encode() for row in rows))
            messages = api['events'](stream, time.monotonic() + 1)
            self.assertEqual({**next(messages), 'kind': 'power-key'}, press)
            self.assertEqual(api['next_edge'](messages, api['ENTRY']), entry)
            self.assertEqual(api['next_edge'](messages, api['EXIT']), exit_)
            with self.assertRaisesRegex(ValueError, 'no complete'):
                next(messages)
        for bad in ({**logind, '_TRANSPORT': 'kernel'}, {**logind, 'MESSAGE_ID': 'other'},
                    {**logind, '_SYSTEMD_UNIT': 'other.service'}, {**entry, '_TRANSPORT': 'journal'},
                    {**entry, '_TRANSPORT': 'kernel'}, {**entry, **kernel, 'SYSLOG_FACILITY': '1'}):
            r, w = os.pipe()
            with os.fdopen(r, 'rb') as stream:
                with os.fdopen(w, 'wb') as out:
                    out.write((json.dumps(bad) + '\n').encode())
                with self.assertRaisesRegex(ValueError, 'source'):
                    next(api['events'](stream, time.monotonic() + 1))

    def test_never_skip_a_duplicate_or_wrong_pm_edge(self):
        press, entry, exit_ = press_receipt()[2:5]
        for expected, events in [(api['ENTRY'], [press, entry]), (api['ENTRY'], [exit_, entry]),
                                 (api['EXIT'], [entry, exit_]), (api['EXIT'], [])]:
            with self.assertRaises(ValueError):
                api['next_edge'](iter(events), expected)

    def test_journal_ready_handshake_rejects_early_event_eof_or_wrong_signal(self):
        for case in ('ok', 'early', 'eof', 'not-ready', 'dead'):
            r, w = os.pipe()
            follower = Mock()
            follower.poll.return_value = 1 if case == 'dead' else None
            notify, sender = socket.socketpair(type=socket.SOCK_DGRAM)
            with notify, sender, os.fdopen(r, 'rb') as stream, os.fdopen(w, 'wb', buffering=0) as writer:
                follower.stdout = stream
                if case == 'early':
                    writer.write(b'early')
                elif case == 'eof':
                    writer.close()
                sender.send(b'STATUS=not ready' if case == 'not-ready' else b'READY=1')
                if case == 'ok':
                    api['wait_for_journal'](notify, follower)
                else:
                    with self.assertRaisesRegex(ValueError, 'journal not ready'):
                        api['wait_for_journal'](notify, follower)

    def test_failed_final_check_or_follower_never_prompts(self):
        for failure in ('second_check', 'journal'):
            pair = receipt()[:2]
            if failure == 'second_check':
                pair[1]['power']['ADP1']['online'] = '1'
            prompts = io.StringIO()
            handshake = Mock(side_effect=ValueError('journal not ready'))
            with (patch.dict(api['observe'].__globals__, snapshot=Mock(side_effect=pair),
                             wait_for_journal=handshake), patch('os.fsync'), patch('time.sleep'),
                  patch('subprocess.check_output', return_value=b'{"__CURSOR":"mock"}'),
                  patch('subprocess.Popen') as journal, redirect_stdout(prompts), self.assertRaises(ValueError)):
                api['observe'](Mock())
            self.assertNotIn('Ready:', prompts.getvalue())
            if failure == 'second_check':
                journal.assert_not_called()
            else:
                handshake.assert_called_once()
                journal.return_value.__enter__.return_value.terminate.assert_called_once()

    def test_stale_or_interrupted_final_check_never_says_ready(self):
        for boot, mono in [(105.1, 105.1), (104, 100.1), (99, 99)]:
            output, prompts = io.StringIO(), io.StringIO()
            output.fileno = lambda: 33
            with (patch.dict(api['observe'].__globals__, snapshot=Mock(side_effect=receipt()[:2]),
                             wait_for_journal=Mock(), clock=Mock(return_value={'boot_s': boot, 'mono_s': mono})),
                  patch('os.fsync'), patch('time.sleep'), patch('subprocess.Popen') as journal,
                  redirect_stdout(prompts), patch('subprocess.check_output', return_value=b'{"__CURSOR":"mock"}'),
                  self.assertRaisesRegex(ValueError, 'stale pre-suspend')):
                api['observe'](output)
            self.assertNotIn('Ready:', prompts.getvalue())
            journal.return_value.__enter__.return_value.terminate.assert_called_once()

    def test_observe_fsync_and_no_request(self):
        for dp2, rows in ((False, receipt()), (True, dp2_receipt())):
            output, prompts = io.StringIO(), io.StringIO()
            output.fileno = lambda: 33
            read = Mock(side_effect=[*rows[:2], *rows[4:]])
            follower = Mock()
            with (patch.dict(api['observe'].__globals__, snapshot=read, events=Mock(return_value=iter(rows[2:4])),
                             wait_for_journal=Mock(), clock=lambda: {'boot_s': 100.1, 'mono_s': 100.1}),
                  patch('os.fsync') as sync, patch('time.sleep') as wait, patch('subprocess.Popen') as journal,
                  redirect_stdout(prompts),
                  patch('subprocess.check_output', return_value=b'{"__CURSOR":"mock"}') as cursor):
                journal.return_value.__enter__.return_value = follower
                self.assertEqual(api['observe'](output, dp2_only=dp2)['flags'], [])
                self.assertEqual(sync.call_count, len(rows))
                self.assertEqual(cursor.call_args.args[0][0], 'journalctl')
                self.assertEqual(journal.call_count, 1)
                self.assertEqual(journal.call_args.args[0][0], 'journalctl')
                self.assertIn('--after-cursor=mock', journal.call_args.args[0])
                follower.terminate.assert_called_once()
                self.assertEqual(wait.call_args_list[:2], [call(50), call(10)])
                self.assertEqual(read.call_args_list, [call(r['kind'], dp2_only=dp2) for r in rows if 'kind' in r])
            self.assertLess(prompts.getvalue().index('do not press yet'), prompts.getvalue().index('Ready:'))
            self.assertEqual([json.loads(line) for line in output.getvalue().splitlines()], rows)

    def test_observe_records_power_key_press(self):
        rows = press_receipt()
        output = io.StringIO()
        output.fileno = lambda: 33
        read = Mock(side_effect=[*rows[:2], *rows[5:]])
        with (patch.dict(api['observe'].__globals__, snapshot=read, events=Mock(return_value=iter(rows[2:5])),
                         wait_for_journal=Mock(), clock=lambda: {'boot_s': 100.1, 'mono_s': 100.1}),
              patch('os.fsync'), patch('time.sleep'), patch('subprocess.Popen') as journal,
              redirect_stdout(io.StringIO()),
              patch('subprocess.check_output', return_value=b'{"__CURSOR":"mock"}')):
            journal.return_value.__enter__.return_value = Mock()
            report = api['observe'](output)
        self.assertEqual(report['flags'], [])
        self.assertAlmostEqual(report['press_to_entry_s'], 9.0)
        written = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual(written, rows)
        self.assertEqual(written[2]['kind'], 'power-key')
        cmd = journal.call_args.args[0]
        self.assertNotIn('-k', cmd)  # would silently suppress the logind message
        self.assertIn('Power key pressed short', next(x for x in cmd if x.startswith('--grep=')))
        self.assertEqual(cmd[cmd.index('_TRANSPORT=kernel'):], [
            '_TRANSPORT=kernel', 'SYSLOG_FACILITY=0', '+', '_TRANSPORT=journal', '_SYSTEMD_UNIT=systemd-logind.service',
            'MESSAGE_ID=b72ea4a2881545a0b50e200e55b9b071'])
        self.assertIn('NOTIFY_SOCKET', journal.call_args.kwargs['env'])

    def test_observe_accepts_a_cycle_without_the_press_row(self):
        rows = receipt()
        output = io.StringIO()
        output.fileno = lambda: 33
        read = Mock(side_effect=[*rows[:2], *rows[4:]])
        with (patch.dict(api['observe'].__globals__, snapshot=read, events=Mock(return_value=iter(rows[2:4])),
                         wait_for_journal=Mock(), clock=lambda: {'boot_s': 100.1, 'mono_s': 100.1}),
              patch('os.fsync'), patch('time.sleep'), patch('subprocess.Popen') as journal,
              redirect_stdout(io.StringIO()),
              patch('subprocess.check_output', return_value=b'{"__CURSOR":"mock"}')):
            journal.return_value.__enter__.return_value = Mock()
            report = api['observe'](output)
        self.assertEqual(report['flags'], [])
        self.assertNotIn('before_to_press_s', report)
        self.assertEqual([json.loads(line) for line in output.getvalue().splitlines()], rows)


if __name__ == '__main__':
    unittest.main()
