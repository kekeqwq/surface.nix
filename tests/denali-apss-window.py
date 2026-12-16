"""Check conditional APSS overlap bounds against enumerated interval histories."""

import hashlib
import io
import json
import runpy
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from itertools import groupby
from pathlib import Path
from unittest.mock import patch

here = Path(__file__).resolve().parent
receipt = runpy.run_path(str(here / 'denali-battery-cycle.py'))['receipt']
api = runpy.run_path(str(here.parent / 'scripts/denali-apss-window.py'))
HZ, analyze, occupancy = (api[k] for k in ('HZ', 'analyze', 'occupancy'))


def history(intervals):
    c, d = intervals[-1] if intervals else (0, 0)
    return {'Count': len(intervals), 'Last Entered At': c, 'Last Exited At': d,
            'Accumulated Duration': sum(y - x for x, y in intervals)}


def paired():
    rows = receipt()
    for i in (0, 1, 4, 5, 6):
        for mode, item in rows[i]['firmware'].items():
            intervals = [(10 * HZ, 11 * HZ)]
            if i >= 4:
                if mode == 'apss':
                    intervals.append((120 * HZ, 1920 * HZ))
                else:
                    intervals.extend([(118 * HZ, 1550 * HZ), (1852 * HZ, 1920 * HZ + 4)])
            item['fields'] = history(intervals)
    return rows


def legacy():
    rows = paired()[1:-1]
    lines = ['date-ignored', rows[3]['kernel'], '/proc/sys/kernel/random/boot_id:this-boot', '/proc/uptime:2300.01 5700.00',
             '/sys/power/pm_wakeup_irq:119', '/sys/power/suspend_stats/success:1', '/sys/power/suspend_stats/fail:0']
    for mode, item in rows[3]['firmware'].items():
        lines.append(f'--- /sys/kernel/debug/qcom_stats/{mode} ---')
        lines.extend(f'{key}: {val}' for key, val in item['fields'].items())
    for row in rows:
        row.pop('firmware', None)
    return rows, '\n'.join(lines)


class Window(unittest.TestCase):
    def test_every_nonempty_nine_tick_history_and_apss_window(self):
        n = 9
        trials = 0
        for mask in range(1, 1 << n):
            runs = []
            for on, slots in groupby(range(n), key=lambda tick: bool(mask & (1 << tick))):
                if on:
                    series = list(slots)
                    runs.append((series[0], series[-1] + 1))
            fields = history(runs)
            for a in range(n):
                # The earlier read is in the last closed gap before APSS
                # (possibly much earlier than a). A run crossing a is new.
                earlier = history([(c, d) for c, d in runs if d <= a])
                for b in range(a + 1, n + 1):
                    actual = sum((mask >> t) & 1 for t in range(a, b))
                    lo, hi = occupancy(a, b, fields)
                    plo, phi = occupancy(a, b, fields, earlier)
                    self.assertTrue(0 <= lo <= plo <= actual <= phi <= hi <= b - a, (mask, a, b))
                    trials += 1
        self.assertEqual(trials, 22995)

    def test_three_positions_of_last_interval(self):
        # Earlier duration can be outside the window on either side. A
        # later exit is not evidence of continuous occupancy until then.
        self.assertEqual(occupancy(10, 100, history([(2, 5), (6, 8)])), (0, 0))
        self.assertEqual(occupancy(10, 100, history([(2, 63), (98, 105)])), (53, 63))
        self.assertEqual(occupancy(10, 100, history([(2, 63), (110, 111)])), (41, 61))
        self.assertEqual(occupancy(10, 100, history([(2, 102)])), (90, 90))
        self.assertEqual(occupancy(10, 100, history([(6, 9), (98, 105)]), history([(6, 9)])), (2, 2))

    def test_large_integer_epoch_no_floating_point_subtraction(self):
        a = 2**63 + 101
        self.assertEqual(occupancy(a, a + 100, history([(a + 99, a + 103)])), (1, 1))
        self.assertEqual(occupancy(a, a + 100, history([(1, a - 1), (a, a + 101)])), (100, 100))

    def test_exclude_inconsistent_closed_history(self):
        f = history([(2, 7)])
        for bad in ({}, None, history([]), f | {'Last Exited At': 1}, f | {'Last Exited At': 2}, f | {'Count': 0},
                    f | {'Accumulated Duration': 6}, f | {'Accumulated Duration': 4}, f | {'Count': True},
                    f | {'Count': 2}, f | {'Accumulated Duration': 8, 'Count': 3}, f | {'Last Exited At': 2**64}):
            with self.assertRaises(ValueError):
                occupancy(10, 100, bad)
        after = history([(2, 7), (14, 20)])
        for old in (history([(1, 12)]), history([(1, 3), (5, 7)]), history([(1, 7)]), {},
                    history([(2, 8)]) | {'Last Exited At': 1}):
            with self.assertRaises(ValueError):
                occupancy(10, 100, after, old)
        with self.assertRaisesRegex(ValueError, 'impossible_window'):
            api['bounds'](10, 100, 15, 20, 7, earliest=9)

    def test_paired_apss_not_os_sleep(self):
        result = analyze(paired())
        self.assertEqual(result['basis'], 'paired')
        self.assertEqual(result['last_closed_apss_ticks'], 1800 * HZ)
        for mode in api['MODES']:
            data = result['modes'][mode]
            self.assertEqual(data['within_apss_s'], [1391, 1500])
            self.assertEqual(data['outside_mode_min_s'], 300)
        self.assertNotIn('interval_mean_W', json.dumps(result))
        rows = paired()
        rows[4]['firmware']['aosd']['fields']['Last Entered At'] = 1930 * HZ
        rows[4]['firmware']['adsp']['fields']['Last Exited At'] += 50 * HZ
        result = analyze(rows)
        self.assertEqual(result['modes']['aosd'], {'excluded': 'open_or_unverified_pair'})
        self.assertEqual(result['modes']['adsp'], {'excluded': 'exit_after_snapshot'})

    def test_unpaired_and_no_silent_substitution(self):
        rows, raw = legacy()
        report = analyze(rows, raw)
        self.assertEqual(report['basis'], 'late_unpaired')
        self.assertEqual(report['modes']['cxsd']['within_apss_s'], [1381, 1501])
        with self.assertRaises(ValueError):
            analyze(rows)
        with self.assertRaises(ValueError):
            analyze(paired(), raw)
        with self.assertRaises(ValueError):
            analyze(paired()[:-1])
        missing = raw.split('--- /sys/kernel/debug/qcom_stats/adsp ---')[0]
        self.assertEqual(analyze(rows, missing)['modes']['adsp'], {'excluded': 'missing_or_invalid_counter'})
        with self.assertRaises(ValueError):
            analyze(rows, raw.replace('/apss ---', '/other ---'))
        rows[0]['counters']['success'] = '1'
        for r in rows[3:]:
            r['counters']['success'] = '2'
        with self.assertRaises(ValueError):
            analyze(rows, raw.replace('success:1', 'success:2'))

    def test_cross_boot_extra_sleep_malformed_or_mismatched_apss(self):
        rows, raw = legacy()
        for was, altered in [('this-boot', 'different'), ('Surface', 'different'), ('fail:0', 'fail:1'),
                             ('success:1', 'success:2'), ('2300.01', '1900'), ('2300.01', 'nan'),
                             ('qcom_stats/', 'rpmh_stats/'), ('Count: 2', 'Count: 2\nCount: 2'),
                             ('/adsp ---', '/apss ---'), ('fail:0', 'fail:0\n/sys/power/suspend_stats/fail:0'),
                             (str(120 * HZ), str(122 * HZ))]:
            with self.subTest(was=was), self.assertRaises(ValueError):
                analyze(rows, raw.replace(was, altered, 1))
        # Another equally long APSS interval fits in the accumulated time.
        another = raw.replace(str(120 * HZ), str(2120 * HZ), 1).replace(str(1920 * HZ), str(3920 * HZ), 1)
        another = another.replace(str(1801 * HZ), str(3601 * HZ), 1)
        with self.assertRaisesRegex(ValueError, 'unique'):
            analyze(rows, another)

    def test_cli_offline_only(self):
        rows, text = legacy()
        raw = '\n'.join(map(json.dumps, rows)).encode()
        out = io.StringIO()
        with (patch.object(sys, 'argv', ['test', 'cycle', '--late', 'snapshot']),
              patch.object(Path, 'read_bytes', side_effect=[raw, text.encode()]) as read,
              patch.dict(api['battery'], snapshot=None, observe=None), redirect_stdout(out)):
            api['main']()
        self.assertEqual(read.call_count, 2)
        answer = json.loads(out.getvalue())
        self.assertEqual(answer.pop('cycle_sha256'), hashlib.sha256(raw).hexdigest())
        self.assertEqual(answer.pop('late_sha256'), hashlib.sha256(text.encode()).hexdigest())
        self.assertEqual(answer, analyze(rows, text))
        with (patch.object(sys, 'argv', ['test', 'cycle', '--late', 'snapshot']),
              patch.object(Path, 'read_bytes', side_effect=[raw, b'']),
              self.assertRaises(SystemExit) as rc, redirect_stderr(io.StringIO())):
            api['main']()
        self.assertEqual(rc.exception.code, 2)


if __name__ == '__main__':
    unittest.main()
