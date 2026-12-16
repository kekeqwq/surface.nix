"""Synthetic Denali receipts only. No hardware, suspend or real-time waits."""
import io
import json
import os
import runpy
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

api = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'scripts/denali-battery-cycle.py'))
preflight, stability, replay = (api[k] for k in ('preflight', 'stability', 'replay'))


def sample(kind, boot, mono, energy, cycles):
    power = {name: {'online': '0'} for name in api['INPUTS']}
    for name in api['GAUGES']:
        power[name] = {'capacity': str(energy // 480000), 'status': 'Discharging',
                       'energy_now': str(energy), 'energy_full': '48000000',
                       'boot_s': boot + 0.001, 'mono_s': mono + 0.001, 'read_s': 0.0005}
    fields = {'Count': 5 + cycles, 'Last Entered At': 100 + cycles * 1000,
              'Last Exited At': 200 + cycles * (1000 + 1500 * api['TICKS_PER_S']),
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
        'firmware': {mode: {'fields': fields.copy(), 'boot_s': boot + 0.002, 'mono_s': mono + 0.002, 'read_s': 0.0002}
                     for mode in api['MODES']},
        'policy': {'board': 'microsoft,denali-oled', 'acwake': 'Y', 'gmu': 'adreno_gmu',
                   'gcc': '1', 'gpucc': '1', 'touch_sleep': 'off', 'touch_ready': True,
                   'wsa_wait': True, 'key_policy': True, 'pmic_key': 'enabled',
                   'wake': {k: 'disabled' for k in ('a600000.usb', 'a800000.usb', 'gpio-keys')}},
    }


def receipt():
    return [sample('settling', 40, 40, 38600000, 0), sample('before', 100, 100, 38400000, 0),
            {'MESSAGE': api['ENTRY'], '__MONOTONIC_TIMESTAMP': '110000000', '_BOOT_ID': 'thisboot',
             '__REALTIME_TIMESTAMP': '110000000'},
            {'MESSAGE': api['EXIT'], '__MONOTONIC_TIMESTAMP': '112900000', '_BOOT_ID': 'thisboot',
             '__REALTIME_TIMESTAMP': '1912900000'},
            sample('first-resume', 1913, 113, 38200000, 1),
            sample('resume-plus-30s', 1943, 143, 38100000, 1),
            sample('resume-plus-60s', 1973, 173, 38000000, 1)]


class BatteryCycle(unittest.TestCase):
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
        b['power']['BAT1']['energy_full'] = '47900000'
        self.assertIn('BAT1:unstable_start', stability(a, b))
        for key, value in [('boot_id', 'other'), ('mono_s', 90), ('counters', {'success': '1', 'fail': '0'})]:
            a, b = receipt()[:2]
            b[key] = value
            self.assertIn('not_one_stable_awake_minute', stability(a, b))

    def test_legacy_missing_counter_baseline_and_gauge_disagreement(self):
        rows = receipt()[1:-1]
        for row in (rows[0], rows[3], rows[4]):
            for k in ('policy', 'typec', 'attachments', 'irq_actions', 'firmware'):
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
                     'no_settling_pair', 'not_verified_bare', 'incomplete_follow_up'):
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

    def test_journal_same_chunk_and_eof(self):
        r, w = os.pipe()
        with os.fdopen(r, 'rb') as stream:
            with os.fdopen(w, 'wb') as out:
                out.write(b''.join((json.dumps(row) + '\n').encode() for row in receipt()[2:4]))
            messages = api['events'](stream, time.monotonic() + 1)
            self.assertEqual([next(messages), next(messages)], receipt()[2:4])
            with self.assertRaisesRegex(ValueError, 'no complete'):
                next(messages)

    def test_observe_fsync_and_no_request(self):
        rows = receipt()
        target = api['observe'].__globals__
        output = io.StringIO()
        output.fileno = lambda: 33
        follower = Mock()
        with patch.dict(target, snapshot=Mock(side_effect=[*rows[:2], *rows[4:]]),
                        events=Mock(return_value=iter(rows[2:4]))), patch('os.fsync') as sync, \
                patch('time.sleep'), patch('subprocess.Popen') as journal, redirect_stdout(io.StringIO()), \
                patch('subprocess.check_output', return_value=b'{"__CURSOR":"mock"}') as cursor:
            journal.return_value.__enter__.return_value = follower
            self.assertEqual(api['observe'](output)['flags'], [])
            self.assertEqual(sync.call_count, len(rows))
            self.assertEqual(cursor.call_args.args[0][0], 'journalctl')
            self.assertEqual(journal.call_count, 1)
            self.assertEqual(journal.call_args.args[0][0], 'journalctl')
            self.assertIn('--after-cursor=mock', journal.call_args.args[0])
            follower.terminate.assert_called_once()
        self.assertEqual([json.loads(line) for line in output.getvalue().splitlines()], rows)


if __name__ == '__main__':
    unittest.main()
