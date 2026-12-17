"""Exercise review, operator gates and a simulated night without any live reads."""

import io
import json
import os
import runpy
import stat
import tempfile
import unittest
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock, patch

here = Path(__file__).resolve().parent
api = runpy.run_path(str(here.parent / 'scripts/denali-gen55-night.py'))
gen55 = runpy.run_path(str(here / 'denali-gen55-check.py'))
fixtures = runpy.run_path(str(here / 'denali-battery-cycle.py'))
review, code, replay = (api[k] for k in ('review', 'review_code', 'replay'))
battery = api['battery']


class Night(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.console = self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch.dict(os.environ, SSH_CONNECTION=''))
        self.tty = self.enterContext(patch('sys.stdin.isatty', return_value=True))
        self.enterContext(patch('sys.stdout.isatty', return_value=True))
        self.enterContext(patch('os.geteuid', return_value=0))
        self.enterContext(patch('time.sleep', side_effect=AssertionError))
        self.enterContext(patch('subprocess.Popen', side_effect=AssertionError))
        self.enterContext(patch('subprocess.check_output', side_effect=AssertionError))
        self.answer = self.enterContext(patch('builtins.input', side_effect=AssertionError))

        self.facts = gen55['good']()
        self.facts.update(current='example', booted='example', gen55='example')
        profile = Mock()
        profile.name = 'system-55-link'
        profile.resolve.return_value = Path('/nix/store/example')
        self.selected = self.enterContext(patch('os.readlink', return_value=profile.name))
        self.cache = {'charge_control_start_threshold': '0', 'charge_control_end_threshold': '0'}
        self.read_cache = Mock(side_effect=lambda path: self.cache[path.name])
        self.enterContext(patch.dict(api['gen55'], snapshot=lambda: self.facts, read=self.read_cache, GEN55=profile))
        self.row = fixtures['receipt']()[0]
        fixtures['add_usb_pm'](self.row)
        fixtures['add_dp_pm'](self.row)
        self.row['policy']['bat1_cache_ms'] = '1000'
        self.row['policy']['pcie_wake'] = fixtures['PCIE_WAKE'].copy()
        self.dp2 = deepcopy(self.row)
        route = fixtures['dp2_receipt']()[0]
        self.dp2.update({k: route[k] for k in ('requested_topology', *battery['TOPOLOGY_KEYS'])})
        self.enterContext(patch.dict(battery, snapshot=lambda kind, *, dp2_only: self.dp2 if dp2_only else self.row))
        # runpy returns a copy; patch the collector's globals too. No accidental
        # fallthrough to sysfs, to the host journal or to a real wait.
        self.collect = battery['observe'].__globals__
        self.enterContext(patch.dict(self.collect, snapshot=Mock(side_effect=AssertionError)))

    def test_review_while_plugged_does_not_arm_or_overwrite(self):
        self.row['power']['ADP1']['online'] = '1'
        api['main']([])
        view = json.loads(self.console.getvalue())
        self.assertIn('ADP1:not_offline', view['bare_preflight_errors_now'])
        self.assertEqual(view['charge_threshold_cache_pct'], [0, 0])
        self.assertEqual(view['bat1_cache_ms'], 1000)
        self.assertEqual(view['usb_pm'], fixtures['usb_settings']())
        self.assertEqual(view['pcie_wake'], fixtures['PCIE_WAKE'])
        self.assertIn('95/100', view['charge_history'])
        self.assertEqual(view['counters'], {'success': '0', 'fail': '0'})
        self.assertNotIn('boot_id', view)
        self.assertNotIn('Ready:', self.console.getvalue())
        self.answer.assert_not_called()
        self.assertEqual(self.read_cache.call_count, 2)

    def test_never_uses_same_release_or_selected_profile_as_boot_proof(self):
        for changes in ({'booted': 'gen52'}, {'adc5_gen3': False}, {'deferred': [api['gen55']['ALARMS'][0]]},
                        {'die_labels': {}}, {'pmic_mC': {}}, {'release': 'another-Surface'}):
            with patch.dict(self.facts, changes), self.assertRaisesRegex(ValueError, 'not verified'):
                review()
        self.selected.return_value = 'system-56-link'
        with self.assertRaisesRegex(ValueError, 'selected system'):
            review()
        self.read_cache.assert_not_called()

    def test_wrong_or_missing_identity_never_gets_a_code(self):
        for key, val in (('boot_id', None), ('kernel', 'other'), ('current', '/nix/store/gen52'),
                         ('booted', '/nix/store/gen52'), ('counters', {'success': '1', 'fail': ''})):
            with patch.dict(self.row, {key: val}), self.assertRaisesRegex(ValueError, 'inconsistent'):
                review()
        with patch.dict(self.row, current='/tmp/example', booted='/tmp/example'), self.assertRaises(ValueError):
            review()

    def test_cache_time_is_a_separate_read_only_gate(self):
        for value in (None, '0', '5000'):
            with (patch.dict(self.row['policy'], bat1_cache_ms=value),
                  self.assertRaisesRegex(ValueError, 'BAT1 cache time')):
                review()
        self.read_cache.assert_not_called()

    def test_dp_control_not_status_or_accounting_binds_review(self):
        initial = code(review()[0])
        self.row['dp_runtime']['ae98000'].update(status='suspended', active_ms=0)
        self.assertEqual(code(review()[0]), initial)
        desc = api['describe'](*review())
        self.assertEqual(desc['dp_control'], fixtures['DP_CONTROL'])
        self.assertEqual(desc['dp_runtime_status']['ae98000'], 'suspended')
        with patch.dict(self.row['policy']['dp_control'], ae90000='on'):
            self.assertNotEqual(code(review()[0]), initial)
        del self.row['policy']['dp_control']
        with self.assertRaisesRegex(ValueError, 'external DP'):
            review()

    def test_dp_controls_constant_but_two_nights_report_separate_awake_intervals(self):
        a, b, rows = self.second_cycle(reboot=True)
        samples = [*rows[:2], *rows[-3:]]
        for row in samples:
            sample = row['dp_runtime']['ae98000']
            sample.update(suspended_ms=sample['active_ms'], active_ms=0, status='suspended')
        self.save_second(b, rows)
        result = api['compare'](a, b)
        self.assertEqual(result['dp_control'], fixtures['DP_CONTROL'])
        self.assertEqual([s['dp_awake']['settling_to_before']['ae98000']['active_delta_ms']
                          for s in result['cycles']], [60000, 0])
        with patch.dict(samples[2]['dp_runtime']['ae98000'], status='error'):
            self.save_second(b, rows)
            with self.assertRaisesRegex(ValueError, 'flagged cycle'):
                api['compare'](a, b)
        for i, row in enumerate(samples):
            row['policy']['dp_control']['ae90000'] = 'on'
            if i in (1, 4):
                self.save_second(b, rows)
                with self.assertRaisesRegex(ValueError, 'flagged cycle' if i == 1 else 'different system'):
                    api['compare'](a, b)
        for row in samples:
            del row['policy']['dp_control']
        self.save_second(b, rows)
        self.assertNotIn('dp_awake', replay(b))
        with self.assertRaisesRegex(ValueError, 'unknown wake'):
            api['compare'](a, b)

    def test_usb_policy_required_for_review_but_not_runtime_status(self):
        initial = code(review()[0])
        self.row['usb_runtime_status']['usb1'] = 'active'
        self.assertEqual(code(review()[0]), initial)
        chain = self.row['policy']['usb_pm']['a800000.usb']
        for role in ('xhci', 'usb2', 'usb3'):
            with patch.dict(chain[role], wakeup='enabled'):
                self.assertNotEqual(code(review()[0]), initial)
            with patch.dict(chain[role], control=None), self.assertRaisesRegex(ValueError, 'USB power policy'):
                review()
        del self.row['policy']['usb_pm']
        with self.assertRaisesRegex(ValueError, 'USB power policy'):
            review()

    def test_pcie_wake_is_required_and_bound_to_the_review(self):
        old = code(review()[0])
        del self.row['policy']['pcie_wake']
        with self.assertRaisesRegex(ValueError, 'PCIe wake'):
            review()
        for device in fixtures['PCIE_WAKE']:
            self.row['policy']['pcie_wake'] = fixtures['PCIE_WAKE'] | {device: None}
            with self.assertRaisesRegex(ValueError, 'PCIe wake'):
                review()
            self.row['policy']['pcie_wake'][device] = (
                'disabled' if fixtures['PCIE_WAKE'][device] == 'enabled' else 'enabled')
            self.assertNotEqual(code(review()[0]), old)

    def test_cache_observation_is_not_a_request_or_a_fallback(self):
        self.cache.update(charge_control_start_threshold='95', charge_control_end_threshold='100')
        self.assertEqual(review()[0]['charge_threshold_cache_pct'], [95, 100])
        for invalid in ('', '-1', '101', 'not available'):
            self.cache['charge_control_end_threshold'] = invalid
            with self.assertRaisesRegex(ValueError, 'cache unavailable'):
                review()

    def test_code_binds_the_review_not_the_meter_or_ac_state(self):
        initial = code(review()[0])
        self.row['power']['BAT1']['energy_now'] = '40000000'
        self.row['power']['ADP1']['online'] = '1'
        self.assertEqual(initial, code(review()[0]))
        for key, val in (('boot_id', 'next-boot'), ('counters', {'success': '1', 'fail': '0'}),
                         ('policy', {**self.row['policy'], 'gmu': 'missing'})):
            with patch.dict(self.row, {key: val}):
                self.assertNotEqual(initial, code(review()[0]))
        with patch.object(Path, 'read_bytes', return_value=b'new source'):
            self.assertNotEqual(initial, code(review()[0]))
        self.cache['charge_control_start_threshold'] = '95'
        self.assertNotEqual(initial, code(review()[0]))

    def test_no_terminal_unreviewed_or_stale_or_not_bare(self):
        self.tty.return_value = False
        with self.assertRaisesRegex(ValueError, 'terminal'):
            api['observe']('open', self.tmp)
        self.answer.assert_not_called()
        self.tty.return_value = True
        self.answer.side_effect = ['', code(review()[0])]
        self.row['counters']['success'] = '1'
        for error in ('reviewed baseline', 'review again'):
            with self.assertRaisesRegex(ValueError, error):
                api['observe']('open', self.tmp)
        self.answer.side_effect = [code(review()[0])]
        self.row['attachments'] = ['port0-partner']
        with self.assertRaisesRegex(ValueError, 'not_bare'):
            api['observe']('open', self.tmp)
        self.assertEqual(list(self.tmp.iterdir()), [])
        self.assertNotIn('Ready:', self.console.getvalue())

    def test_ssh_marker_or_cancelled_input_never_takes_a_snapshot(self):
        for remote in ('ssh', ''):
            self.answer.side_effect = EOFError
            with (patch.dict(os.environ, SSH_CONNECTION=remote), redirect_stderr(io.StringIO()),
                  self.assertRaises(SystemExit) as rc):
                api['main'](['--observe', 'open'])
            self.assertEqual(rc.exception.code, 2)
            self.read_cache.assert_not_called()
        self.assertEqual(self.answer.call_count, 1)
        self.assertNotIn('Ready:', self.console.getvalue())

    def test_drift_between_code_check_and_settling_stops_before_prompt(self):
        self.answer.side_effect = [code(review()[0])]
        changed = deepcopy(self.row)
        changed['counters']['fail'] = '1'
        with (patch.dict(self.collect, snapshot=Mock(return_value=changed)),
              self.assertRaisesRegex(ValueError, 'before settling')):
            api['observe']('detached', self.tmp)
        self.assertNotIn('Ready:', self.console.getvalue())

    def test_dp2_review_separate_code_route_and_no_arm(self):
        bare = code(review()[0])
        external = code(review(dp2_only=True)[0])
        self.assertNotEqual(bare, external)
        self.dp2['power']['ADP1']['online'] = '1'
        api['main'](['--dp2-only'])
        view = json.loads(self.console.getvalue())
        self.assertEqual(view['review_code'], external)
        self.assertEqual(view['requested_topology'], 'dp2-only')
        self.assertEqual(view['port1_orientation'], 'normal')
        self.assertIn('ADP1:not_offline', view['dp2_only_preflight_errors_now'])
        self.assertNotIn('bare_preflight_errors_now', view)
        self.assertNotIn('boot_id', view)
        self.answer.assert_not_called()
        self.answer.side_effect = [bare, external, external]
        for dp2, reason in ((True, 'review again'), (False, 'review again'), (True, 'ADP1:not_offline')):
            with self.assertRaisesRegex(ValueError, reason):
                api['observe']('open', self.tmp, dp2_only=dp2)
        with patch.dict(self.dp2['typec'], port1='reverse'):
            self.assertNotEqual(code(review(dp2_only=True)[0]), external)
        self.assertEqual(list(self.tmp.iterdir()), [])
        self.assertNotIn('Ready:', self.console.getvalue())

    def test_dp2_review_requires_the_open_dual_route(self):
        for changes in ({'attachments': ['port0-partner', 'port1-partner']},
                        {'port1_power_role': 'source [sink]'}, {'requested_topology': 'bare'},
                        {'usb': {**self.dp2['usb'], '3-1': ['0781', '557d']}},
                        {'usb': {**self.dp2['usb'], '1-1': ['1050', '0001']}},
                        {'enabled': {**self.dp2['enabled'], 'card1-eDP-1': 'disabled', 'card2-eDP-1': 'enabled'}},
                        {'enabled': {**self.dp2['enabled'], 'card1-DP-2': 'disabled'}}):
            with patch.dict(self.dp2, changes), self.assertRaisesRegex(ValueError, 'upper-port'):
                review(dp2_only=True)
        for posture in ['folded', 'detached']:
            with self.assertRaisesRegex(ValueError, 'keyboard open'):
                api['observe'](posture, self.tmp, dp2_only=True)
        with patch.dict(os.environ, SSH_CONNECTION='remote'), self.assertRaisesRegex(ValueError, 'terminal'):
            api['observe']('open', self.tmp, dp2_only=True)
        self.answer.assert_not_called()
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_dp2_online_sink_or_meter_gap_blocks_start(self):
        for field, changes, reason in [
            ('ucsi_sinks', {'ucsi-source-psy-controller.1': '1'}, 'ucsi_sink'),
            ('power', {'qcom-battmgr-usb': {'online': '1'}}, 'not_offline'),
            ('power', {'BAT1': {**self.dp2['power']['BAT1'], 'capacity': '100'}}, 'outside_screen_range'),
            ('power', {'BAT1': {**self.dp2['power']['BAT1'], 'energy_now': '36000000'}}, 'meter_gap')]:
            with patch.dict(self.dp2[field], changes), self.assertRaisesRegex(ValueError, reason):
                self.answer.side_effect = [code(review(dp2_only=True)[0])]
                api['observe']('open', self.tmp, dp2_only=True)
        self.assertEqual(list(self.tmp.iterdir()), [])
        self.assertNotIn('Ready:', self.console.getvalue())

    def test_dp2_review_to_settling_and_minute_route_drift(self):
        changed, before = fixtures['dp2_receipt'](orientation='reverse')[:2]
        for row in (changed, before):
            row['policy'] = deepcopy(self.dp2['policy'])
        self.answer.side_effect = [code(review(dp2_only=True)[0])] * 2
        for samples, reason in (([changed], 'before settling'),
                                ([deepcopy(self.dp2), before], 'not_one_stable_awake_minute')):
            with (patch.dict(self.collect, snapshot=Mock(side_effect=samples), journal_cursor=lambda: 'private'),
                  patch('time.sleep'), self.assertRaisesRegex(ValueError, reason)):
                api['observe']('open', self.tmp, dp2_only=True)
        self.assertNotIn('Ready:', self.console.getvalue())

    def simulated_night(self, *, dp2_only=False):
        rows = fixtures['dp2_receipt' if dp2_only else 'receipt']()
        fixtures['extend_sleep'](rows, 27000)
        for row in [*rows[:2], *rows[4:]]:
            fixtures['add_usb_pm'](row)
            fixtures['add_dp_pm'](row)
            row['policy']['bat1_cache_ms'] = '1000'
            row['policy']['pcie_wake'] = fixtures['PCIE_WAKE'].copy()
        for idx, row in enumerate(rows[4:]):
            for gauge in battery['GAUGES']:
                row['power'][gauge].update(energy_now=str(36400000 - idx * 100000), capacity='75')
        press = fixtures['press_receipt']()[2]
        read = Mock(side_effect=deepcopy([*rows[:2], *rows[4:]]))
        self.answer.side_effect = [code(review(dp2_only=dp2_only)[0])]
        with (patch.dict(self.collect, snapshot=read, journal_cursor=lambda: 'private',
                         journal_follower=lambda _: nullcontext(None), clock=lambda: {'boot_s': 100.1, 'mono_s': 100.1},
                         events=lambda *_: iter([press, *rows[2:4]])), patch('time.sleep')):
            result = api['observe']('open', self.tmp, dp2_only=dp2_only)
        self.assertEqual([c.kwargs['dp2_only'] for c in read.call_args_list], [dp2_only] * 5)
        path, = self.tmp.glob('*.jsonl')
        return result, path

    def test_dp2_private_offline_replay_is_never_bare(self):
        report, path = self.simulated_night(dp2_only=True)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertTrue(path.name.startswith('denali-dp2-gen55.'))
        self.assertEqual(report['requested_topology'], 'dp2-only')
        self.assertEqual(report['flags'], [])
        self.assertEqual(report['press_to_entry_s'], 9)
        self.assertEqual(len(report['dp2_samples']), 5)
        self.assertEqual(report['review_code'], code(review(dp2_only=True)[0]))
        self.assertNotIn('budget_for_actual_sleep', report)
        with (patch.dict(battery, snapshot=Mock(side_effect=AssertionError)),
              patch('os.geteuid', return_value=123), redirect_stdout(io.StringIO()) as buf):
            api['main'](['--dp2-only', '--replay', str(path)])
        self.assertEqual(json.loads(buf.getvalue()), report)
        with self.assertRaisesRegex(ValueError, 'bare night'):
            replay(path)
        with self.assertRaisesRegex(ValueError, 'bare night'):
            api['compare'](path, path)
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as rc:
            api['main'](['--dp2-only', '--compare', str(path), str(path)])
        self.assertEqual(rc.exception.code, 2)
        rows = [json.loads(line) for line in path.read_bytes().splitlines()]
        for altered in (rows[:-1], fixtures['dp2_receipt'](), fixtures['receipt']()):
            with self.assertRaises(ValueError):
                api['replay_rows'](altered, dp2_only=True)
        with patch.object(Path, 'read_bytes', return_value=b'unrelated source'), self.assertRaisesRegex(
                ValueError, 'exact recording scripts'):
            api['replay_rows'](rows, dp2_only=True)

    def test_dp2_review_must_match_the_actual_profile_and_initial_route(self):
        _, path = self.simulated_night(dp2_only=True)
        rows = [json.loads(line) for line in path.read_bytes().splitlines()]
        for r in rows[:2]:
            r['typec']['port1'] = 'reverse'
        with self.assertRaisesRegex(ValueError, 'inconsistent night'):
            api['replay_rows'](rows, dp2_only=True)
        # Even a self-consistent bare code cannot stand in for DP-2 provenance.
        self.save_second(path, rows)
        with self.assertRaisesRegex(ValueError, 'inconsistent night'):
            replay(path, dp2_only=True)
        for row in rows[:2]:
            row['enabled']['card1-eDP-1'] = 'disabled'
        with self.assertRaisesRegex(ValueError, 'upper-port'):
            api['replay_rows'](rows, dp2_only=True)

    def test_dp2_panel_change_reported_without_erasing_generic_flags(self):
        _, path = self.simulated_night(dp2_only=True)
        rows = [json.loads(line) for line in path.read_bytes().splitlines()]
        rows[-3]['enabled']['card1-eDP-1'] = 'disabled'
        report = api['replay_rows'](rows, dp2_only=True)
        self.assertIn('enabled:changed', report['flags'])
        self.assertIn('resume-plus-30s:topology_changed', report['flags'])
        self.assertEqual(report['dp2_samples']['first-resume'],
                         {'edp_enabled': 'disabled', 'dp2_enabled': 'enabled', 'same_route_except_edp_enabled': True})
        for change in [lambda r: r['enabled'].update({'card1-DP-2': 'disabled'}),
                       lambda r: r['enabled'].update({'card1-eDP-1': None}),
                       lambda r: r['typec'].update(port1='reverse'),
                       lambda r: r['usb'].update({'3-1': ['0781', '557d']}),
                       lambda r: r['ucsi_sinks'].update({'ucsi-source-psy-controller.1': '1'}),
                       lambda r: r.update(port1_power_role='source [sink]')]:
            for idx in (-3, -2, -1):
                altered = deepcopy(rows)
                change(altered[idx])
                sample = api['replay_rows'](altered, dp2_only=True)['dp2_samples'][altered[idx]['kind']]
                self.assertFalse(sample['same_route_except_edp_enabled'])
        rows[2]['__MONOTONIC_TIMESTAMP'] = '100001000'
        self.assertIn('press_before_meter_reads_completed', api['replay_rows'](rows, dp2_only=True)['flags'])
        rows.pop(2)
        self.assertIn('missing_initiating_press', api['replay_rows'](rows, dp2_only=True)['flags'])

    def test_eight_hour_receipt_is_private_and_replays_offline(self):
        result, path = self.simulated_night()
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        with self.assertRaisesRegex(ValueError, 'dp2-only night'):
            replay(path, dp2_only=True)
        self.assertEqual(result['os_sleep_s'], 28800)
        self.assertEqual(result['awake_s'], 13)
        self.assertEqual(result['keyboard_reported'], 'open')
        self.assertEqual(result['gauges']['BAT1']['drop_uWh'], 2000000)
        self.assertAlmostEqual(result['gauges']['BAT1']['interval_mean_W'], 7200 / 28813)
        self.assertNotIn('passed', result)
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        self.assertEqual([r['kind'] for r in rows if 'review' in r], ['settling'])
        self.assertEqual(len(rows[0]['review']['scripts_sha256']), 4)
        self.assertEqual(result['review_code'], code(review()[0]))
        with (patch.dict(api['gen55'], snapshot=Mock(side_effect=AssertionError)),
              patch('os.geteuid', return_value=123), redirect_stdout(io.StringIO()) as buf):
            api['main'](['--replay', str(path)])
        self.assertEqual(json.loads(buf.getvalue()), result)
        self.assertEqual(self.console.getvalue().count('Ready:'), 1)

    def test_offline_rejects_changed_context_and_partial_or_legacy_receipts(self):
        _, path = self.simulated_night()
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        for key, val in (('review_code', 'invalid'), ('charge_threshold_cache_pct', [95, 100]),
                         ('scripts_sha256', {}), ('charge_history', 'restored'), ('keyboard_reported', 'unknown')):
            changed = deepcopy(rows)
            changed[0]['review'][key] = val
            path.write_text('\n'.join(map(json.dumps, changed)))
            with self.assertRaisesRegex(ValueError, 'inconsistent night'):
                replay(path)
        for invalid in (rows[:-1], fixtures['receipt'](), fixtures['dp2_receipt']()):
            path.write_text('\n'.join(map(json.dumps, invalid)))
            with self.assertRaises(ValueError):
                replay(path)

    def second_cycle(self, *, reboot=False, extra_s=0):
        _, first = self.simulated_night()
        rows = [json.loads(line) for line in first.read_bytes().splitlines()]
        second = self.tmp / 'second.jsonl'
        # Start from the same recording schema. For a continuous boot advance
        # MONOTONIC by awake time only and preserve the first cycle's sleep.
        for row in rows:
            if 'boot_id' not in row:
                if reboot:
                    row['_BOOT_ID'] = 'newboot'
                else:
                    row['__MONOTONIC_TIMESTAMP'] = str(int(row['__MONOTONIC_TIMESTAMP']) + 500_000_000)
                continue
            if reboot:
                row['boot_id'] = 'new-boot'
            else:
                row['counters']['success'] = str(int(row['counters']['success']) + 1)
                for obj in [row, *row['firmware'].values(), *row['dp_runtime'].values(),
                            *(row['power'][g] for g in battery['GAUGES'])]:
                    obj['mono_s'] += 500
                    obj['boot_s'] += 500 + 28800
                for mode, counter in row['firmware'].items():
                    if row['kind'] in ('settling', 'before'):
                        counter['fields'] = deepcopy(rows[-1]['firmware'][mode]['fields'])
                        continue
                    fields = counter['fields']
                    ticks = (28800 if mode == 'apss' else 1500) * battery['TICKS_PER_S']
                    fields['Count'] += 1
                    fields['Accumulated Duration'] += ticks
                    for k in ('Last Entered At', 'Last Exited At'):
                        fields[k] += 29300 * battery['TICKS_PER_S']
        # 1 mWh over the eight-hour budget, but the meter mean including
        # 13 awake seconds is just under 0.30 W. Never pool the two nights.
        for i, row in enumerate(rows[-3:]):
            for g in battery['GAUGES']:
                row['power'][g].update(energy_now=str(35999000 - 100000 * i), capacity='74')
        fixtures['extend_sleep'](rows[:2] + rows[3:], extra_s)
        self.save_second(second, rows)
        return first, second, rows

    @staticmethod
    def save_second(path, rows):
        review = rows[0]['review']
        review['baseline'] = {k: rows[0][k] for k in api['IDENTITY']}
        review['review_code'] = code({k: v for k, v in review.items() if k not in ('review_code', 'keyboard_reported')})
        path.write_text('\n'.join(map(json.dumps, rows)))

    def test_compare_offline_separate_budgets_no_dilution_or_awake_subtraction(self):
        a, b, _ = self.second_cycle()
        with (patch('os.geteuid', return_value=123), redirect_stdout(io.StringIO()) as buf,
              patch.dict(battery, snapshot=Mock(side_effect=AssertionError))):
            api['main'](['--compare', str(a), str(b)])
        result = json.loads(buf.getvalue())
        self.assertTrue(result['same_boot'])
        first, second = result['cycles']
        self.assertTrue(first['covers_8h'] and second['covers_8h'])
        self.assertNotEqual(first['cycle_sha256'], second['cycle_sha256'])
        self.assertEqual(result['bat1_cache_ms'], 1000)
        self.assertEqual(result['pcie_wake'], fixtures['PCIE_WAKE'])
        self.assertEqual(first['BAT1']['read_ms'], [0.5, 0.5])
        self.assertAlmostEqual(first['BAT1']['read_awake_limit_s'], 13.0005)
        self.assertEqual(first['BAT1']['before_uWh'] - first['BAT1']['first_uWh'], 2000000)
        self.assertEqual(first['BAT1']['budget_for_actual_sleep']['200mW']['remaining_uWh'], -400000)
        self.assertEqual(first['BAT1']['budget_for_actual_sleep']['300mW']['remaining_uWh'], 400000)
        self.assertLess(second['BAT1']['interval_mean_W'], 0.30)
        self.assertEqual(second['BAT1']['budget_for_actual_sleep']['300mW']['remaining_uWh'], -1000)
        self.assertEqual(second['BAT1']['extra_drop_since_first_uWh'], {'30s': 100000, '60s': 200000})
        self.assertNotIn('passed', result)
        self.assertNotIn('boot_id', buf.getvalue())
        self.assertNotIn('/nix/store/', buf.getvalue())

    def test_exact_budget_and_independent_coarse_gauge(self):
        a, b, rows = self.second_cycle()
        first = rows[-3]['power']
        first['BAT1'].update(energy_now='36000000', capacity='75')
        first['qcom-battmgr-bat'].update(energy_now='36480000', capacity='76')
        self.save_second(b, rows)
        result = api['compare'](a, b)['cycles'][1]
        self.assertEqual(result['BAT1']['budget_for_actual_sleep']['300mW']['remaining_uWh'], 0)
        self.assertEqual(result['pmic_minus_sam_uWh'], [0, 480000])
        self.assertEqual(result['qcom_diagnostic']['drop_uWh'], 1920000)
        self.assertEqual(result['qcom_diagnostic']['percent_grid_fit']['steps'], 4)
        first['qcom-battmgr-bat'].update(energy_now='36000000', capacity='75')
        for row in rows:
            if 'enabled' in row:
                row['enabled']['card1-eDP-1'] = 'disabled'  # still bare, but different initial state
        self.save_second(b, rows)
        with self.assertRaisesRegex(ValueError, 'topology'):
            api['compare'](a, b)

    def test_separate_boot_and_actual_shorter_duration(self):
        a, b, rows = self.second_cycle(reboot=True, extra_s=-3600)
        for r in rows[:2]:
            r['policy']['wake']['gpio-keys'] = 'enabled'  # before first oneshot
        self.save_second(b, rows)
        result = api['compare'](a, b)
        self.assertFalse(result['same_boot'])
        second = result['cycles'][1]
        self.assertFalse(second['covers_8h'])
        self.assertEqual(second['BAT1']['budget_for_actual_sleep']['300mW']['budget_uWh'], 2100000)

    def test_duplicate_overlap_and_counter_reuse_rejected(self):
        a, b, rows = self.second_cycle()
        for paths in [(a, a), (b, a)]:
            with self.assertRaisesRegex(ValueError, 'duplicate'):
                api['compare'](*paths)
        b.write_text('\n'.join(json.dumps(json.loads(line), sort_keys=True) for line in a.read_text().splitlines()))
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            api['compare'](a, b)
        for row in rows:
            if 'counters' in row:
                row['counters']['success'] = str(int(row['counters']['success']) - 1)
        self.save_second(b, rows)
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            api['compare'](a, b)

    def test_compare_counts_awake_time_inside_pm_and_rejects_unexplained_sleep(self):
        a, b, rows = self.second_cycle()
        for extra, reason in [(20, 'long awake'), (0, 'unexplained sleep')]:
            changed = deepcopy(rows)
            if extra:
                changed[4]['__MONOTONIC_TIMESTAMP'] = str(int(changed[4]['__MONOTONIC_TIMESTAMP']) + extra * 1000000)
            for row in (changed[-3:] if extra else [*changed[:2], *changed[-3:]]):
                for obj in [row, *row['firmware'].values(), *(row['power'][g] for g in battery['GAUGES'])]:
                    obj['boot_s'] += extra or 60
                    obj['mono_s'] += extra
            self.save_second(b, changed)
            with self.assertRaisesRegex(ValueError, reason):
                api['compare'](a, b)

    def test_compare_preserves_unpaired_adsp_but_not_an_invalid_apss(self):
        a, b, rows = self.second_cycle()
        for mode in ('adsp', 'apss'):
            f = rows[-3]['firmware'][mode]['fields']
            f['Last Entered At'] = f['Last Exited At'] + 1
            self.save_second(b, rows)
            if mode == 'apss':
                with self.assertRaisesRegex(ValueError, 'flagged cycle'):
                    api['compare'](a, b)
            else:
                self.assertEqual(api['compare'](a, b)['cycles'][1]['cycle_flags'], ['unpaired:adsp'])

    def test_compare_requires_matching_context_even_with_recomputed_codes(self):
        a, b, original = self.second_cycle()
        for field, val in [('keyboard_reported', 'folded'), ('charge_threshold_cache_pct', [95, 100]),
                           ('scripts_sha256', dict.fromkeys(api['SOURCES'], '1' * 64))]:
            rows = deepcopy(original)
            rows[0]['review'][field] = val
            self.save_second(b, rows)
            with self.assertRaisesRegex(ValueError, 'different system|recording scripts'):
                api['compare'](a, b)
        for row in original:
            if 'kernel' in row:
                row['current'] = row['booted'] = '/nix/store/other-system'
        self.save_second(b, original)
        with self.assertRaisesRegex(ValueError, 'different system'):
            api['compare'](a, b)

    def test_usb_only_parent_wake_gets_the_oneshot_exception(self):
        a, b, rows = self.second_cycle(reboot=True)
        samples = [*rows[:2], *rows[-3:]]
        for row in samples[:2]:
            row['policy']['wake']['a600000.usb'] = 'enabled'
        samples[1]['usb_runtime_status']['usb3'] = 'active'
        self.save_second(b, rows)
        result = api['compare'](a, b)
        self.assertEqual(result['usb_pm'], fixtures['usb_settings']())
        self.assertEqual(result['cycles'][1]['wake_before']['a600000.usb'], 'enabled')
        self.assertEqual(result['cycles'][1]['usb_runtime_status']['before']['usb3'], 'active')
        for role in ('xhci', 'usb2', 'usb3'):
            for i, row in enumerate(samples):
                row['policy']['usb_pm']['a600000.usb'][role]['wakeup'] = 'enabled'
                if i in (1, 4):
                    self.save_second(b, rows)
                    with self.assertRaisesRegex(ValueError, 'flagged cycle' if i == 1 else 'different system'):
                        api['compare'](a, b)
            for row in samples:
                row['policy']['usb_pm']['a600000.usb'][role]['wakeup'] = 'disabled'
        for row in samples:
            del row['policy']['usb_pm']
        self.save_second(b, rows)
        self.assertNotIn('usb_pm_before', replay(b))
        with self.assertRaisesRegex(ValueError, 'unknown wake'):
            api['compare'](a, b)

    def test_pcie_wake_never_inherits_the_usb_and_lid_exception(self):
        a, b, rows = self.second_cycle(reboot=True)
        snapshots = [*rows[:2], *rows[-3:]]
        for row in snapshots[:2]:
            row['policy']['pcie_wake']['wlan'] = 'enabled'
        self.save_second(b, rows)
        with self.assertRaisesRegex(ValueError, 'flagged cycle'):
            api['compare'](a, b)
        for row in snapshots[-3:]:
            row['policy']['pcie_wake']['wlan'] = 'enabled'
        self.save_second(b, rows)
        with self.assertRaisesRegex(ValueError, 'different system'):
            api['compare'](a, b)
        for row in snapshots:
            del row['policy']['pcie_wake']
        self.save_second(b, rows)
        self.assertNotIn('pcie_wake_before', replay(b))
        with self.assertRaisesRegex(ValueError, 'unknown wake'):
            api['compare'](a, b)

    def test_compare_refuses_missing_press_policy_change_and_suspect_followups(self):
        a, b, original = self.second_cycle()
        for change, reason in [
            (lambda r: r.pop(2), 'initiating press'),
            (lambda r: r[2].update(__MONOTONIC_TIMESTAMP='600001000'), 'before the meter'),
            (lambda r: r[-3].update(irq_actions='other'), 'flagged cycle'),
            (lambda r: r[-2]['policy'].update(wsa_wait=False), 'resume policy'),
            (lambda r: r[-1]['policy'].update(bat1_cache_ms='0'), 'resume policy'),
            (lambda r: r[-1]['power']['BAT1'].update(energy_now='36000000'), 'rose'),
            (lambda r: r[-1]['power'][battery['GAUGES'][1]].update(energy_now='30000000'), 'meter gap'),
            (lambda r: r[-2]['power']['ADP1'].update(online='1'), 'flagged cycle'),
        ]:
            rows = deepcopy(original)
            change(rows)
            self.save_second(b, rows)
            with self.assertRaisesRegex(ValueError, reason):
                api['compare'](a, b)

    def test_cli_refuses_unprivileged_review(self):
        with patch('os.geteuid', return_value=1000), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as rc:
            api['main']([])
        self.assertEqual(rc.exception.code, 2)
        self.read_cache.assert_not_called()


if __name__ == '__main__':
    unittest.main()
