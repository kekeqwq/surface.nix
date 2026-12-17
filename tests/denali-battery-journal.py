"""Exercise the real systemd journal reader against a private, synthetic file only."""

import runpy
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

api = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'scripts/denali-battery-cycle.py'))
BOOT = '44332211' * 4
KERNEL = '_TRANSPORT=kernel\nSYSLOG_FACILITY=0'
LOGIND = '_TRANSPORT=journal\n_SYSTEMD_UNIT=systemd-logind.service\nMESSAGE_ID=' + api['POWER_KEY_ID']
PRESS = (LOGIND, api['POWER_KEY'])
ENTRY = (KERNEL, api['ENTRY'])
EXIT = (KERNEL, api['EXIT'])


class FileJournal:
    # Substitute only the journal file and boot. No fallback to host logs;
    # both the cursor and the follower must go through this adapter.
    PIPE = subprocess.PIPE

    def __init__(self, path):
        self.path = path
        self.reader = Path(shutil.which('journalctl')).resolve(strict=True)
        self.writer = self.reader.parent.parent / 'lib/systemd/systemd-journal-remote'
        self.stamp = 0

    def command(self, cmd):
        if cmd[:3] != ['journalctl', '-b', '0']:
            raise ValueError('unexpected journal command')
        return [self.reader, '--file=' + str(self.path), '--boot=' + BOOT, *cmd[3:]]

    def check_output(self, cmd, **kwargs):
        return subprocess.check_output(self.command(cmd), **kwargs)

    def Popen(self, cmd, **kwargs):
        return subprocess.Popen(self.command(cmd), **kwargs)

    def append(self, *events):
        # Journal export format, stdin -> file. No network listeners or services.
        data = []
        for origin, message in events:
            self.stamp += 1000
            data.append(f'__REALTIME_TIMESTAMP={1700000000000000 + self.stamp}\n'
                        f'__MONOTONIC_TIMESTAMP={self.stamp}\n_BOOT_ID={BOOT}\n'
                        f'{origin}\nMESSAGE={message}\n\n')
        subprocess.run([self.writer, '--output=' + str(self.path), '--split-mode=none', '-'],
                       input=''.join(data), text=True, check=True, timeout=5)


class JournalTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.journal = FileJournal(Path(tmp.name) / 'synthetic.journal')
        self.enterContext(patch.dict(api['journal_cursor'].__globals__, subprocess=self.journal))
        self.journal.append(EXIT, (KERNEL, 'new baseline'))
        self.cursor = api['journal_cursor']()

    def test_ready_then_delivery(self):
        with api['journal_follower'](self.cursor) as stream:
            # None of these four records is the initiating press or PM entry.
            self.journal.append((LOGIND.replace('logind', 'other'), api['POWER_KEY']),
                                (LOGIND[:-32] + 'a' * 32, api['POWER_KEY']),
                                (KERNEL.replace('FACILITY=0', 'FACILITY=1'), api['ENTRY']),
                                (KERNEL, 'unrelated kernel message'), PRESS, ENTRY, PRESS, EXIT)
            events = api['events'](stream, time.monotonic() + 5)
            for expected, stamp in [(PRESS, 7000), (ENTRY, 8000), (EXIT, 10000)]:
                edge = api['next_edge'](events, expected[1])
                self.assertEqual(edge['_BOOT_ID'], BOOT)
                self.assertEqual(int(edge['__MONOTONIC_TIMESTAMP']), stamp)
                self.assertEqual(set(edge), set(api['JOURNAL_FIELDS']))

    def test_initial_replay_rejected_before_prompt(self):
        self.journal.append(PRESS)
        with self.assertRaisesRegex(ValueError, 'before prompt'), api['journal_follower'](self.cursor):
            self.fail('an already recorded press must not reach Ready')


if __name__ == '__main__':
    unittest.main()
