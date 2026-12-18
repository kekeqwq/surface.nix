"""Offline examples and counterexamples, no private inputs or sleep requests."""

import hashlib
import io
import json
import os
import runpy
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from itertools import product
from pathlib import Path
from unittest.mock import patch

here = Path(__file__).resolve().parent
api = runpy.run_path(str(here.parent / 'scripts/denali-standby-scaling.py'))
fx = runpy.run_path(str(here / 'denali-battery-edges.py'))
paired, extended, HZ = fx['fixtures']['paired'], fx['extended'], fx['HZ']
analyze, project, bounds = (api[k] for k in ('analyze', 'project', 'bounds'))


def dock(rows, *, other_boot=True):
    example = fx['profile']['dp2_receipt']()[0]
    for row in rows:
        if 'kind' in row:
            row.update({k: example[k] for k in ('requested_topology', *api['battery']['TOPOLOGY_KEYS'])})
            if other_boot:
                row.update(boot_id='another', current='/nix/store/new', booted='/nix/store/new')
        elif other_boot:
            row['_BOOT_ID'] = 'another'
    return rows


def vector(sleep, lo, hi, count, drop=100000):
    return {'os_sleep_s': sleep, 'BAT1_awake_range_s': [8, 12], 'BAT1_drop_uWh': drop,
            'modes': {m: {'within_os_sleep_s': [lo, hi], 'count_delta': count} for m in api['MODES']}}


class Scaling(unittest.TestCase):
    def test_alternative_requirements_and_limiting_terms(self):
        a, b = vector(10, 5, 8, 2), vector(20, 14, 16, 10, 600000)
        b['modes']['ddr']['count_delta'] = 11
        got = bounds(a, b)
        self.assertEqual(got['BAT1_drop_ratio'], 6)
        self.assertEqual(got['feature_ratio_upper']['os_sleep'], 2)
        self.assertEqual(got['feature_ratio_upper']['adsp_outside'], 3)
        for label, k in [('time_only', 3.2), ('time_and_whole_pair_counts', 5.5)]:
            item = got[label]
            self.assertEqual(item['max_ratio'], k)
            gap = 600000 - k * 100000
            self.assertAlmostEqual(item['exact_drops']['B_awake_mean_min_W'], gap * 0.0036 / 12)
            error = item['zero_B_awake_energy']['required_drop_error_bound_uWh']
            self.assertAlmostEqual(600000 - error, k * (100000 + error))
        self.assertEqual(len(got['time_only']['limiting_terms']), 4)
        self.assertEqual(got['time_and_whole_pair_counts']['limiting_terms'], ['ddr_whole_pair_count'])
        self.assertNotIn('apss', json.dumps(got))

    def test_envelope_for_nonnegative_costs_and_complement(self):
        # Different sleep lengths, different inside/outside times, whole-pair
        # counts, arbitrary nonnegative weights. The bound is attainable.
        a, b = vector(11, 3, 9, 2), vector(17, 4, 14, 12)
        result = bounds(a, b)
        for label, count_costs in [('time_only', [0]), ('time_and_whole_pair_counts', [0, 1, 2])]:
            ratios = []
            for x, y, base, inside, outside, entry in product(range(3, 10), range(4, 15), *[range(3)] * 3, count_costs):
                cost = base * 11 + inside * x + outside * (11 - x) + entry * 2
                if cost:
                    ratios.append((base * 17 + inside * y + outside * (17 - y) + entry * 12) / cost)
            self.assertEqual(result[label]['max_ratio'], max(ratios))
            self.assertEqual(result[label]['exact_drops']['B_awake_mean_min_W'], 0)
            self.assertEqual(result[label]['zero_B_awake_energy']['required_drop_error_bound_uWh'], 0)
        self.assertEqual(result['time_only']['max_ratio'], 6.5)
        self.assertEqual(result['time_and_whole_pair_counts']['max_ratio'], 6.5)

    def test_no_finite_bound_without_positive_bare_denominators(self):
        b = vector(15, 0, 15, 10)
        for lo, hi in ((0, 8), (2, 10)):
            with self.assertRaisesRegex(ValueError, 'no finite bound'):
                bounds(vector(10, lo, hi, 2), b)

    def test_cadence_uses_each_real_pair_not_sleep_or_battery(self):
        a, b = extended(), dock(paired())
        fx['add_awake'](a, 60)
        for key in ('boot_s', 'mono_s'):
            a[4]['firmware']['ddr'][key] += 0.25
        result = analyze(a, b)
        self.assertFalse(result['same_boot'] or result['same_system'])
        got = result['A_bare']
        self.assertEqual(got['cycle_flags'], api['battery']['replay'](a)['flags'])
        self.assertIn('long_awake_boundary', got['cycle_flags'])
        self.assertIn('unpaired:adsp', got['cycle_flags'])
        ddr, adsp = (got['modes'][m] for m in ('ddr', 'adsp'))
        self.assertEqual(ddr['endpoint'], 'first-resume')
        self.assertAlmostEqual(ddr['count_per_sample_s'], 2 / 1873.25)
        self.assertEqual(adsp['endpoint'], 'resume-plus-30s')
        self.assertAlmostEqual(adsp['count_per_sample_s'], 4 / 1903)
        self.assertAlmostEqual(adsp['mean_completed_ms'], (1501.8 + 4 / HZ) * 250)
        self.assertAlmostEqual(adsp['awake_limit_s'], 103.0002)
        self.assertEqual(result['B_dp2_only']['modes']['adsp']['endpoint'], 'first-resume')
        a[4]['firmware']['adsp']['fields']['Accumulated Duration'] += 5 * HZ
        for row in (a[1], a[4]):
            row['power']['BAT1']['power_now'] = '99999999'
        self.assertEqual(analyze(a, b), result)

    def test_press_validated_not_invented_and_coarse_meter_retained(self):
        a = paired()
        for row in a[4:]:
            row['power']['qcom-battmgr-bat']['energy_now'] = '38400000'
        old = project(a, 'bare')
        self.assertIn('qcom-battmgr-bat:changed_full_plateau_or_no_drop', old['cycle_flags'])
        self.assertFalse(old['initiating_press_recorded'])
        a.insert(2, fx['profile']['press_receipt']()[2])
        self.assertEqual(project(a, 'bare'), old | {'initiating_press_recorded': True})
        a[2]['_BOOT_ID'] = 'other'
        with self.assertRaises(ValueError):
            project(a, 'bare')

    def test_same_boot_requires_separate_ordered_cycles_in_either_order(self):
        a, b = paired(), fx['consecutive']()[0]
        self.assertTrue(analyze(a, dock(deepcopy(b), other_boot=False))['same_boot'])
        self.assertTrue(analyze(b, dock(deepcopy(a), other_boot=False))['same_system'])
        with self.assertRaises(ValueError):
            analyze(a, dock(paired(), other_boot=False))
        for change in ('boot_time', 'count', 'system', 'firmware'):
            altered = dock(deepcopy(b), other_boot=False)
            for row in altered:
                if 'kind' not in row:
                    continue
                if change == 'system':
                    row.update(current='/nix/store/x', booted='/nix/store/x')
                if change == 'count':
                    row['counters']['success'] = str(int(row['counters']['success']) - 1)
                if change == 'firmware':
                    row['firmware']['ddr']['fields']['Count'] -= 1
                if change == 'boot_time':
                    for obj in [row, *row['firmware'].values(), *(row['power'][k] for k in api['battery']['GAUGES'])]:
                        obj['boot_s'] += 3
            project(altered, 'dp2-only')  # valid alone
            with self.assertRaises(ValueError, msg=change):
                analyze(a, altered)

    def test_reject_wrong_roles_legacy_cycles_and_unstable_edges(self):
        for a, b in [(paired(), paired()), (dock(paired()), paired()), (paired(), dock(extended())[:-1]),
                     (fx['fixtures']['legacy']()[0], dock(paired()))]:
            with self.assertRaises(ValueError):
                analyze(a, b)
        for i, key, value in [(4, 'irq_actions', None), (5, 'boot_id', 'changed'), (6, 'pm_test', '[core] none'),
                              (0, 'attachments', ['port0-partner']), (4, 'mem_sleep', '[s2idle] deep')]:
            rows = paired()
            rows[i][key] = value
            with self.assertRaises(ValueError, msg=key):
                project(rows, 'bare')

    def test_reject_bad_meters_clocks_and_policies(self):
        for i, k, v in [(4, 'energy_now', '38400000'), (4, 'energy_now', '37000000'), (6, 'energy_now', '38300000'),
                        (5, 'status', 'Charging'), (0, 'energy_now', 38600000.5), (1, 'read_s', False)]:
            rows = paired()
            rows[i]['power']['BAT1'][k] = v
            with self.assertRaises(ValueError, msg=(i, k)):
                project(rows, 'bare')
        for i in (4, 5, 6):
            rows = paired()
            rows[i]['policy']['wsa_wait'] = False
            with self.assertRaises(ValueError):
                project(rows, 'bare')

    def test_inconsistent_firmware_excludes_entire_model(self):
        for mode, key, value in [('apss', 'Count', 9), ('cxsd', 'Count', 1), ('aosd', 'Count', 2**32),
                                 ('cxsd', 'Last Entered At', 1921 * HZ), ('adsp', 'Last Exited At', 2000 * HZ),
                                 ('ddr', 'Accumulated Duration', 69 * HZ + 4), ('ddr', 'Count', False)]:
            rows = extended()
            for row in rows[4:]:
                row['firmware'][mode]['fields'][key] = value
            with self.assertRaises(ValueError, msg=(mode, key)):
                project(rows, 'bare')
        for mode in ('cxsd', 'apss', 'adsp'):
            rows = extended()
            rows[6]['firmware'][mode]['fields']['Count'] += 1
            with self.assertRaises(ValueError):
                project(rows, 'bare')
            for i in (0, 1, 4, 5, 6):
                rows = extended()
                rows[i]['firmware'][mode]['boot_s'] += 0.1
                with self.assertRaises(ValueError):
                    project(rows, 'bare')

    def test_zero_history_allowed_only_at_start(self):
        rows = paired()
        for row in rows[:2]:
            old = row['firmware']['ddr']['fields']
            old.update(dict.fromkeys(old, 0))
        self.assertEqual(project(rows, 'bare')['modes']['ddr']['count_delta'], 3)
        for row in rows[4:]:
            row['firmware']['ddr']['fields'] = old.copy()
        with self.assertRaises(ValueError):
            project(rows, 'bare')

    def test_cli_binds_both_files_and_rejects_bad_input_privately(self):
        with tempfile.TemporaryDirectory() as tmp, patch('subprocess.Popen', side_effect=AssertionError):
            paths = [Path(tmp) / k for k in ('private-bare', 'private-dp')]
            for path, rows in zip(paths, (extended(), dock(paired())), strict=True):
                path.write_bytes(('\n'.join(map(json.dumps, rows)) + '\n').encode())
            out = io.StringIO()
            with redirect_stdout(out):
                api['main'](list(map(str, paths)))
            report = json.loads(out.getvalue())
            for role, path in zip(('A_bare', 'B_dp2_only'), paths, strict=True):
                self.assertEqual(report[role]['cycle_sha256'], hashlib.sha256(path.read_bytes()).hexdigest())
            for token in ('private-', '/nix/store', 'this-boot', 'qualified', 'sleep_power'):
                self.assertNotIn(token, out.getvalue())
            other = Path(tmp) / 'private-bad'
            other.symlink_to(paths[1])
            fifo = Path(tmp) / 'private-fifo'
            os.mkfifo(fifo)
            for bad in (other, fifo, b'x' * 262145, paths[1].read_bytes().replace(b'{', b'{"kind":0,', 1)):
                if isinstance(bad, bytes):
                    paths[1].write_bytes(bad)
                    bad = paths[1]
                err = io.StringIO()
                with redirect_stderr(err), self.assertRaises(SystemExit) as rc:
                    api['main']([str(paths[0]), str(bad)])
                self.assertEqual(rc.exception.code, 2)
                self.assertNotIn('private-', err.getvalue())


if __name__ == '__main__':
    unittest.main()
