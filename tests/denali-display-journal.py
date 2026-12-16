"""Synthetic display history; never query the running desktop or journal."""

import hashlib
import io
import json
import re
import runpy
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

here = Path(__file__).resolve().parent
api = runpy.run_path(str(here.parent / 'scripts/denali-display-journal.py'))
receipt = runpy.run_path(str(here / 'denali-battery-cycle.py'))['receipt']
project = api['project']
BOOT = 'a' * 32
KERNEL = {'_TRANSPORT': 'kernel', 'SYSLOG_FACILITY': '0'}
NIRI = {'_TRANSPORT': 'stdout', '_SYSTEMD_USER_UNIT': 'niri.service', '_COMM': 'niri', '_UID': '1000',
        '_PID': '2400', '_EXE': '/nix/store/' + 'b' * 32 + '-niri-26.04/bin/niri', '_SYSTEMD_INVOCATION_ID': 'c' * 32}
LOGIND = {'_SYSTEMD_UNIT': 'systemd-logind.service', '_COMM': 'systemd-logind', '_TRANSPORT': 'journal'}
EXIT = '1970-01-01T08:31:52+08:00'
SECRET = 'private-unrelated-payload'


def cycle():
    rows = receipt()
    for row in rows:
        row['boot_id' if 'kind' in row else '_BOOT_ID'] = BOOT
    return rows


def event(us, message, origin=NIRI):
    return {**origin, '_BOOT_ID': BOOT, '__MONOTONIC_TIMESTAMP': str(112900000 + us),
            '__REALTIME_TIMESTAMP': str(1912900000 + us), 'MESSAGE': message}


def journal():
    entry, leave = cycle()[2:4]
    return [event(-4000000, '2026-12-01T01:02:03.123456Z  INFO niri::niri: locking session'),
            entry | KERNEL,
            event(-15000, 'Lid closed.', LOGIND), leave | KERNEL,
            event(3000, 'DEBUG niri::niri: laptop lid closed'),
            event(4000, 'DEBUG niri::backend::tty: disconnecting connector: "eDP-1"'),
            event(4100, 'DEBUG niri::niri: putting output DP-2 at x=-350 y=0'),
            event(60000001, 'Lid opened.', LOGIND),
            event(60000003, '\x1b[34mDEBUG\x1b[0m niri::niri: laptop lid opened'),
            event(60000003, 'DEBUG niri::backend::tty: connecting connector: eDP-1'),
            event(60070000, 'DEBUG niri::niri: putting output eDP-1 at x=0 y=0'),
            event(64000000, ' INFO niri::niri: unlocking session')]


class DisplayJournal(unittest.TestCase):
    def test_project(self):
        rows = journal()
        for row in rows:
            self.assertRegex(row['MESSAGE'], api['FILTER'])
        report = project(rows, BOOT, cycle()[2:4])
        self.assertEqual(report, project(rows, BOOT, 1912))
        self.assertEqual(report['pm_entry_us_from_pm_exit'], -2900000)
        self.assertEqual(report['window_us_from_pm_exit'], [-62900000, 90000000])
        self.assertEqual(report['events_us_from_pm_exit'], [
            [-4000000, 'lock_request'], [-15000, 'logind_lid_closed'], [3000, 'niri_lid_closed'],
            [4000, 'edp_disconnecting'], [4100, 'dp2_placed'], [60000001, 'logind_lid_opened'],
            [60000003, 'niri_lid_opened'], [60000003, 'edp_connecting'], [60070000, 'edp_placed'],
            [64000000, 'unlock']])
        self.assertNotRegex(json.dumps(report), 'visible|locked|flash|passed|PID|niri.service|/nix/store|eDP-1|' + BOOT)

    def test_connection_attempt_is_not_placement_or_first_frame(self):
        events = project(journal()[:-2], BOOT, 1912)['events_us_from_pm_exit']
        self.assertEqual(events[-1][1], 'edp_connecting')
        self.assertNotIn('edp_placed', str(events))
        self.assertEqual(api['classify'](event(1, 'INFO niri::niri: locking session (replacing existing dead lock)')),
                         'lock_replacement')

    def test_allowlist(self):
        opening = journal()[9]
        for change in ({'_EXE': '/usr/bin/niri'}, {'_COMM': 'child'}, {'_TRANSPORT': 'journal'},
                       {'_SYSTEMD_USER_UNIT': 'unrelated.service'}, {'_EXE': NIRI['_EXE'].replace('26.04', '27.01')}):
            self.assertIsNone(api['classify'](opening | change))
        for msg in (SECRET + opening['MESSAGE'], opening['MESSAGE'] + '0', opening['MESSAGE'] + '\n' + SECRET,
                    'DEBUG niri::niri: putting output eDP-1', 'DEBUG niri::niri: putting output eDP-1 at x=0 y=1 ' + SECRET,
                    'DEBUG niri::niri: locking session', 'Lid opened.', ['not', 'string'], None):
            self.assertIsNone(api['classify'](event(1, msg)))
        self.assertIsNone(api['classify'](event(1, 'Lid opened.', LOGIND | {'_COMM': 'other'})))

    def test_journal_byte_array(self):
        raw = (b'\x1b[2m2026-12-01T01:02:03.123456Z\x1b[0m \x1b[34mDEBUG\x1b[0m '
               b'\x1b[2mniri::niri\x1b[0m\x1b[2m:\x1b[0m laptop lid opened')
        rows = journal()
        rows[8]['MESSAGE'] = list(raw)
        self.assertEqual(project(rows, BOOT, 1912), project(journal(), BOOT, 1912))
        for damaged in ([False], [300], [-1], [255], [None], [['duplicate']], [32] * 1025, [10], [13], [27, 93]):
            self.assertIsNone(api['classify'](event(10, damaged + list(raw))))
        self.assertIsNone(api['classify'](event(10, [list(raw), list(raw)])))

    def test_wrong_cycle_and_missing_sources_rejected(self):
        rows = journal()
        for invalid in (rows[:1] + rows[2:], rows[:3] + rows[4:], rows[:4] + [rows[3]] + rows[4:],
                        [rows[1], rows[2], rows[3]], list(reversed(rows))):
            with self.assertRaises(ValueError):
                project(invalid, BOOT, 1912)
        for idx, field, bad in ((0, '_BOOT_ID', 'd'*32), (1, 'MESSAGE', 'PM: suspend entry (s2idle)'),
                                (3, 'SYSLOG_FACILITY', '1'), (3, '__MONOTONIC_TIMESTAMP', '110000000'),
                                (3, '__REALTIME_TIMESTAMP', '1912900100'), (4, '_PID', '3'), (4, '_UID', '0'),
                                (5, '_SYSTEMD_INVOCATION_ID', 'd'*32), (7, '__MONOTONIC_TIMESTAMP', 'bad')):
            altered = journal()
            altered[idx][field] = bad
            with self.subTest(idx=idx, field=field), self.assertRaises(ValueError):
                project(altered, BOOT, cycle()[2:4])
        rows[1]['__REALTIME_TIMESTAMP'] = '111000000'
        with self.assertRaises(ValueError):
            project(rows, BOOT, cycle()[2:4])
        with self.assertRaises(ValueError):
            project(rows, BOOT, 1913)

    def test_no_neighbor_splicing(self):
        earlier = event(-12900000, 'PM: suspend exit', KERNEL)
        later = event(30000000, 'PM: suspend entry (deep)', KERNEL)
        tie = event(15000000, 'DEBUG niri::niri: laptop lid opened')
        rows = [earlier, *journal()[:7], tie, later, *journal()[7:]]
        r = project(rows, BOOT, 1912)
        self.assertEqual(r['window_us_from_pm_exit'], [-7899999, 14999999])
        self.assertNotRegex(str(r), 'opened|edp_connecting|unlock')
        for extra in (journal()[3], journal()[1] | {'__MONOTONIC_TIMESTAMP': '112900000'}):
            with self.assertRaises(ValueError):
                project([*journal()[:4], extra, *journal()[4:]], BOOT, 1912)

    def test_cycle_binding_and_legacy(self):
        for rows in [cycle(), cycle()[1:-1]]:
            raw = b'\n'.join(json.dumps(row).encode() for row in rows)
            self.assertEqual(api['selection'](Mock(read_bytes=Mock(return_value=raw)), None),
                             (BOOT, cycle()[2:4], hashlib.sha256(raw).hexdigest()))
        for rows in [cycle()[:-1], cycle()[1:-2]]:
            raw = b'\n'.join(json.dumps(row).encode() for row in rows)
            with self.assertRaises(ValueError):
                api['selection'](Mock(read_bytes=Mock(return_value=raw)), None)
        self.assertEqual(api['selection'](None, [BOOT, EXIT]), (BOOT, 1912, None))
        for pair in ([BOOT[:8], EXIT], [BOOT, EXIT[:-6]], [BOOT, EXIT.replace('52+', '52.123+')]):
            with self.assertRaises(ValueError):
                api['selection'](None, pair)

    def test_read_only_bounded_query(self):
        def data(rows):
            return SimpleNamespace(stdout=b'\n'.join(json.dumps(row).encode() for row in reversed(rows)))
        with patch.object(subprocess, 'run', return_value=data(journal())) as run:
            self.assertEqual(list(api['collect'](BOOT)), journal())
            cmd = run.call_args.args[0]
            self.assertEqual(cmd[0], 'journalctl')
            for option in ('--boot=' + BOOT, '--reverse', '--lines=4097', '_SYSTEMD_USER_UNIT=niri.service', '_COMM=niri'):
                self.assertIn(option, cmd)
            self.assertNotIn('--follow', cmd)
            self.assertEqual(run.call_args.kwargs['timeout'], 20)
            self.assertTrue(run.call_args.kwargs['check'])
            run.return_value = data([{}] * (api['LIMIT'] + 1))
            with self.assertRaises(ValueError):
                api['collect'](BOOT)

    def test_cli_does_not_leak_raw_data(self):
        rows = journal() + [event(70000000, SECRET + ' locking session')]
        for data, expected in (([json.dumps(r) for r in rows], 0), ([SECRET], 2), ([], 2)):
            result = SimpleNamespace(stdout='\n'.join(reversed(data)).encode())
            out, err = io.StringIO(), io.StringIO()
            with (patch.object(sys, 'argv', ['display', '--archived', BOOT, EXIT]),
                  patch.object(subprocess, 'run', return_value=result), redirect_stdout(out), redirect_stderr(err)):
                if expected:
                    with self.assertRaises(SystemExit) as exc:
                        api['main']()
                    self.assertEqual(exc.exception.code, expected)
                    self.assertEqual(out.getvalue(), '')
                else:
                    api['main']()
                    self.assertIsNone(json.loads(out.getvalue())['cycle_sha256'])
            self.assertNotRegex(out.getvalue() + err.getvalue(), re.escape(SECRET) + '|/nix/store|Traceback|' + BOOT)


if __name__ == '__main__':
    unittest.main()
