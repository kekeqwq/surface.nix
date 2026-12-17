"""No devices, journal, sleep, or private receipts: test only the offline extension."""

import hashlib
import io
import json
import runpy
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

here = Path(__file__).resolve().parent
api = runpy.run_path(str(here.parent / 'scripts/denali-battery-edges.py'))
fixtures = runpy.run_path(str(here / 'denali-apss-window.py'))
profile = runpy.run_path(str(here / 'denali-battery-cycle.py'))
analyze, HZ = api['analyze'], api['HZ']
ADSP = 'adsp_before_to_plus_30s'


def extended():
    rows = fixtures['paired']()
    first, p30, p60 = rows[4:]
    # An adjusted open read after resume, then two identical closed reads.
    opened = 1920 * HZ + HZ // 5
    live = first['firmware']['adsp']['fields']
    live['Count'] += 1
    live['Last Entered At'] = opened
    live['Accumulated Duration'] += 42
    intervals = [(10 * HZ, 11 * HZ), (118 * HZ, 1550 * HZ), (1852 * HZ, 1920 * HZ + 4),
                 (opened, 1921 * HZ), (1922 * HZ, 1923 * HZ)]
    for row in p30, p60:
        row['firmware']['adsp']['fields'] = fixtures['history'](intervals)
    return rows


def add_awake(rows, seconds):
    for row in rows[2:4]:
        row['__MONOTONIC_TIMESTAMP'] = str(int(row['__MONOTONIC_TIMESTAMP']) + 1000000 * seconds)
    for row in rows[4:]:
        for item in [row, *row['firmware'].values(), *(row['power'][k] for k in api['battery']['GAUGES'])]:
            for clock in ('boot_s', 'mono_s'):
                item[clock] += seconds


def consecutive():
    current = fixtures['paired']()
    previous = fixtures['paired']()[4]['firmware']
    for row in current:
        if 'kind' not in row:
            row['__MONOTONIC_TIMESTAMP'] = str(int(row['__MONOTONIC_TIMESTAMP']) + 600_000_000)
            continue
        resumed = row['counters']['success'] == '1'
        row['counters']['success'] = '2' if resumed else '1'
        for item in [row, *row['firmware'].values(), *(row['power'][k] for k in api['battery']['GAUGES'])]:
            item['boot_s'] += 2400
            item['mono_s'] += 600
        for mode, item in row['firmware'].items():
            old = previous[mode]['fields']
            item['fields'] = old.copy()
            if resumed:
                start = (2520 if mode == 'apss' else 2521) * HZ
                item['fields'].update({'Count': old['Count'] + 1, 'Last Entered At': start,
                                       'Last Exited At': 4320 * HZ,
                                       'Accumulated Duration': old['Accumulated Duration'] + 4320 * HZ - start})
    return current, fixtures['legacy']()


class Edges(unittest.TestCase):
    def test_validated_operator_press_is_not_an_extra_meter_sample(self):
        rows = extended()
        expected = analyze(rows)
        rows.insert(2, profile['press_receipt']()[2])
        self.assertEqual(analyze(rows), expected)
        self.assertEqual(len(rows), 8)
        rows[2]['_BOOT_ID'] = 'other'
        with self.assertRaisesRegex(ValueError, 'power key press'):
            analyze(rows)

    def test_awake_requirement_is_not_a_correction(self):
        rows = extended()
        r = analyze(rows)['BAT1']
        self.assertAlmostEqual(r['read_start_to_entry_s'], 9.999)
        self.assertAlmostEqual(r['between_pm_edges_awake_s'], 2.9)
        self.assertAlmostEqual(r['exit_to_read_start_s'], 0.101)
        self.assertEqual(r['drop_uWh'], 200000)
        for key, expected in [('settling', 200000), ('first_to_30s', 100000), ('30s_to_60s', 100000)]:
            self.assertEqual(r[key]['drop_uWh'], expected)
        for got, expected in zip(r['awake_range_s'], (12.9995, 13.0005), strict=True):
            self.assertAlmostEqual(got, expected)
        for item in r['necessary_if_sleep_at_most']:
            needed = 0.2 - item['target_W'] / 2
            self.assertAlmostEqual(item['awake_min_Wh'], needed)
            self.assertAlmostEqual(item['awake_mean_min_W'], needed * 3600 / 13.0005)
        for i in (0, 1, 4, 5, 6):
            rows[i]['power']['BAT1']['power_now'] = '123456789'
        self.assertEqual(analyze(rows)['BAT1'], r)
        rows[5]['power']['BAT1']['energy_now'] = '37100000'
        altered = analyze(rows)['BAT1']
        self.assertNotIn('interval_mean_W', altered['30s_to_60s'])
        self.assertEqual(altered['necessary_if_sleep_at_most'], r['necessary_if_sleep_at_most'])

    def test_small_drop_is_not_a_pass_and_plateau_is_not_zero_watts(self):
        rows = profile['dp2_receipt']()
        rows[4]['power']['BAT1']['energy_now'] = '38390000'
        report = analyze(rows)
        self.assertEqual(report['requested_topology'], 'dp2-only')
        for item in report['BAT1']['necessary_if_sleep_at_most']:
            self.assertEqual((item['awake_min_Wh'], item['awake_mean_min_W']), (0, 0))
        self.assertNotIn('passed', json.dumps(report))
        for energy in ('38400000', '38500000'):
            rows[4]['power']['BAT1']['energy_now'] = energy
            self.assertIn('excluded', analyze(rows)['BAT1'])

    def test_wider_window_keeps_original_flags_and_apss_refusal(self):
        rows = extended()
        add_awake(rows, 60)
        original = api['battery']['replay'](rows)
        report = analyze(rows)
        self.assertEqual(report['cycle_flags'], original['flags'])
        self.assertIn('long_awake_boundary', report['cycle_flags'])
        self.assertIn('unpaired:adsp', report['cycle_flags'])
        self.assertNotIn('sleep_overlap_s', original['firmware']['adsp'])
        with self.assertRaisesRegex(ValueError, 'close sample boundaries'):
            api['window']['analyze'](rows)
        pair = report[ADSP]
        self.assertEqual(pair['count_delta'], 4)
        self.assertEqual(pair['duration_ticks_delta'], 1501 * HZ + 4 * HZ // 5 + 4)
        self.assertEqual(pair['sample_s'], 1903)
        self.assertAlmostEqual(pair['sleep_overlap_s']['awake_limit'], 103.0002)
        self.assertAlmostEqual(pair['sleep_overlap_s']['min'], pair['duration_s'] - 103.0002)
        self.assertAlmostEqual(pair['sleep_overlap_s']['max'], pair['duration_s'])
        rows[4]['firmware']['adsp']['fields']['Accumulated Duration'] += 500
        self.assertEqual(analyze(rows), report)

    def test_never_substitute_for_a_missing_or_unstable_counter(self):
        for i, mode, key, value in [(4, 'adsp', 'Count', 1), (4, 'adsp', 'Last Entered At', 1922 * HZ),
                                    (4, 'adsp', 'Last Exited At', 10 * HZ), (4, 'apss', 'Count', 0),
                                    (5, 'apss', 'Count', 4), (6, 'apss', 'Count', 4),
                                    (6, 'adsp', 'Accumulated Duration', 5), (5, 'adsp', 'Count', True)]:
            rows = extended()
            rows[i]['firmware'][mode]['fields'][key] = value
            r = analyze(rows)
            self.assertIn('excluded', r[ADSP], (i, mode, key))
            self.assertIn('awake_range_s', r['BAT1'])
        for i in (4, 5, 6):
            rows = extended()
            rows[i]['firmware']['adsp']['read_s'] = 2
            self.assertIn('excluded', analyze(rows)[ADSP])
        self.assertIn('excluded', analyze(fixtures['paired']())[ADSP])

    def test_matching_late_reads_are_not_enough(self):
        for key, value in [('Last Entered At', 1930 * HZ), ('Last Exited At', 1958 * HZ), ('Count', 4),
                           ('Accumulated Duration', HZ * 1923), ('Accumulated Duration', HZ * 2)]:
            rows = extended()
            for row in rows[5:]:
                row['firmware']['adsp']['fields'][key] = value
            self.assertIn('excluded', analyze(rows)[ADSP], key)
        rows = extended()
        for row in rows[4:]:
            row['firmware']['apss']['fields']['Last Entered At'] += 2 * HZ
            row['firmware']['apss']['fields']['Accumulated Duration'] -= 2 * HZ
        self.assertIn('excluded', analyze(rows)[ADSP])

    def test_no_legacy_incomplete_mixed_or_interrupted_cycles(self):
        for rows in (extended()[:-1], fixtures['legacy']()[0]):
            with self.assertRaises(ValueError):
                analyze(rows)
        for i, key, value in [(0, 'kernel', 'other'), (6, 'boot_id', 'other'), (5, 'boot_s', 1944),
                              (6, 'counters', {'success': '2', 'fail': '0'}), (4, 'attachments', ['port0-partner'])]:
            rows = extended()
            rows[i][key] = value
            with self.assertRaises(ValueError):
                analyze(rows)
        for field, value in [('boot_s', 1942), ('energy_full', '48010000'), ('status', 'Charging')]:
            rows = extended()
            rows[5]['power']['BAT1'][field] = value
            result = analyze(rows)
            self.assertIn('excluded', result['BAT1'])
            self.assertIn('sleep_overlap_s', result[ADSP])

    def test_same_boot_ceiling_uses_os_sleep_not_apss_or_last_interval(self):
        rows, (old, late) = consecutive()
        # The old APSS lasted half a second less than OS sleep; the old
        # cumulative amount includes one second of history before APSS.
        for i in (0, 1, 4, 5, 6):
            fields = rows[i]['firmware']['apss']['fields']
            fields['Accumulated Duration'] -= HZ // 2
            if i < 2:
                fields['Last Exited At'] -= HZ // 2
        late = late.replace(f'Last Exited At: {1920 * HZ}\n', f'Last Exited At: {1920 * HZ - HZ // 2}\n')
        late = late.replace(str(1801 * HZ), str(1801 * HZ - HZ // 2))
        result = analyze(rows, (old, late))['first_cycle_comparison']
        self.assertEqual(result['earlier_os_sleep_s'], 1800)
        item = result['modes']['cxsd']
        ceiling, floor = (1501 + 4 / HZ) / 1800, (1799 - 13.0002) / 1800
        self.assertAlmostEqual(item['earlier_upper_fraction'], ceiling)
        self.assertAlmostEqual(item['current_lower_fraction'], floor)
        self.assertAlmostEqual(item['difference_lower_percentage_points'], (floor - ceiling) * 100)
        self.assertEqual(result['modes']['adsp']['current_endpoint'], 'first-resume')

    def test_comparison_labels_a_wider_adsp_window_and_preserves_exclusion(self):
        rows, prior = consecutive()
        live = rows[4]['firmware']['adsp']['fields']
        live['Count'] += 1
        live['Last Entered At'] = 4320 * HZ + HZ // 4
        live['Accumulated Duration'] += 42
        for r in rows[5:]:
            f = r['firmware']['adsp']['fields']
            f['Count'] += 2
            f['Last Entered At'], f['Last Exited At'] = 4322 * HZ, 4323 * HZ
            f['Accumulated Duration'] += HZ * 7 // 4
        item = analyze(rows, prior)['first_cycle_comparison']['modes']['adsp']
        self.assertEqual(item['current_endpoint'], 'resume-plus-30s')
        rows[6]['firmware']['adsp']['fields']['Count'] += 1
        self.assertIn('excluded', analyze(rows, prior)['first_cycle_comparison']['modes']['adsp'])

    def test_no_cross_boot_or_changed_history_comparison(self):
        for mutation in ('boot', 'pm', 'time', 'history', 'late', 'missing'):
            rows, (old, late) = consecutive()
            if mutation == 'boot':
                for row in old:
                    if 'kind' in row:
                        row['boot_id'] = 'another'
                    else:
                        row['_BOOT_ID'] = 'another'
                late = late.replace('this-boot', 'another')
            elif mutation == 'pm':
                for row in rows:
                    if 'kind' in row:
                        row['counters']['success'] = str(int(row['counters']['success']) + 1)
            elif mutation == 'time':
                for row in rows:
                    if 'kind' in row:
                        row['boot_s'] += 5
                        for item in (*row['firmware'].values(), *(row['power'][k] for k in api['battery']['GAUGES'])):
                            item['boot_s'] += 5
            elif mutation == 'history':
                rows[0]['firmware']['ddr']['fields']['Count'] += 1
            elif mutation == 'late':
                late = late.replace('2300.01', '2440.00')
            else:
                late = late.split('--- /sys/kernel/debug/qcom_stats/adsp ---')[0]
            with self.assertRaises(ValueError, msg=mutation):
                analyze(rows, (old, late))

    def test_comparison_cli_binds_all_three_files(self):
        rows, (old, late) = consecutive()
        files = ['\n'.join(map(json.dumps, group)).encode() for group in (rows, old)] + [late.encode()]
        out = io.StringIO()
        with (patch.object(sys, 'argv', ['test', 'cycle', '--compare-first', 'old', 'late']),
              patch.object(Path, 'read_bytes', side_effect=files) as read, redirect_stdout(out)):
            api['main']()
        self.assertEqual(read.call_count, 3)
        report = json.loads(out.getvalue())
        compare = report['first_cycle_comparison']
        self.assertEqual([report['cycle_sha256'], compare['earlier_sha256'], compare['counters_sha256']],
                         [hashlib.sha256(raw).hexdigest() for raw in files])

    def test_cli_uses_only_the_receipt(self):
        rows = extended()
        raw = '\n'.join(map(json.dumps, rows)).encode()
        out = io.StringIO()
        with (patch.object(sys, 'argv', ['test', 'cycle']), patch.object(Path, 'read_bytes', return_value=raw) as read,
              patch('subprocess.Popen', side_effect=AssertionError), redirect_stdout(out)):
            api['main']()
        read.assert_called_once()
        self.assertEqual(json.loads(out.getvalue()), analyze(rows) | {'cycle_sha256': hashlib.sha256(raw).hexdigest()})
        with (patch.object(sys, 'argv', ['test', 'cycle']), patch.object(Path, 'read_bytes', return_value=b'[]'),
              redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as rc):
            api['main']()
        self.assertEqual(rc.exception.code, 2)


if __name__ == '__main__':
    unittest.main()
