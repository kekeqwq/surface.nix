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
        self.enterContext(patch.dict(battery, snapshot=lambda kind: self.row))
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

    def simulated_night(self):
        rows = fixtures['receipt']()
        fixtures['extend_sleep'](rows, 27000)
        for idx, row in enumerate(rows[4:]):
            for gauge in battery['GAUGES']:
                row['power'][gauge].update(energy_now=str(36400000 - idx * 100000), capacity='75')
        press = fixtures['press_receipt']()[2]
        read = Mock(side_effect=deepcopy([*rows[:2], *rows[4:]]))
        self.answer.side_effect = [code(review()[0])]
        with (patch.dict(self.collect, snapshot=read, journal_cursor=lambda: 'private',
                         journal_follower=lambda _: nullcontext(None), clock=lambda: {'boot_s': 100.1, 'mono_s': 100.1},
                         events=lambda *_: iter([press, *rows[2:4]])), patch('time.sleep')):
            result = api['observe']('open', self.tmp)
        path, = self.tmp.glob('*.jsonl')
        return result, path

    def test_eight_hour_receipt_is_private_and_replays_offline(self):
        result, path = self.simulated_night()
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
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

    def test_cli_refuses_unprivileged_review(self):
        with patch('os.geteuid', return_value=1000), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as rc:
            api['main']([])
        self.assertEqual(rc.exception.code, 2)
        self.read_cache.assert_not_called()


if __name__ == '__main__':
    unittest.main()
