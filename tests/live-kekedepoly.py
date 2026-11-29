#!/usr/bin/env python3
from pathlib import Path
import runpy
import unittest
from unittest.mock import patch

api = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'live/kekedepoly.py'))
blank = {'type': 'disk', 'pttype': 'gpt', 'mountpoints': []}
parts = [{'children': [{'type': 'part', 'partn': i, 'path': f'/dev/nvme0n1p{i}'} for i in (1, 2)]}]


class LiveEnrollment(unittest.TestCase):
    def test_requires_empty_gpt(self):
        api['require_empty_gpt']([blank])
        for row in ({'pttype': None}, {'pttype': 'dos'}, {'type': 'part'},
                    {'mountpoints': ['/mnt']}, {'children': [{'type': 'part'}]}):
            with self.subTest(row=row), self.assertRaises(ValueError):
                api['require_empty_gpt']([blank | row])

    def test_prepares_then_enrolls_and_opens(self):
        prepare = api['prepare']
        disk = '/dev/nvme0n1'
        with patch.dict(prepare.__globals__) as env:
            env.update(capture=lambda *argv: '/dev/sda1 iso9660' if argv[0] == 'findmnt' else '/dev/hidraw7: key\n',
                       ancestry=lambda device: {device},
                       block_info=lambda _dev, fields: parts if 'PARTN' in fields else [blank])
            with patch.object(Path, 'exists', return_value=False):
                calls = []
                env['execute'] = lambda *args, **kw: calls.append((args, kw))
                prepare(disk)
                self.assertEqual([args[0] for args, kw in calls],
                                 ['sfdisk', 'udevadm', 'mkfs.fat', 'cryptsetup', 'systemd-cryptenroll', 'cryptsetup'])
                self.assertEqual(calls[0][0][-1], disk)
                self.assertEqual(calls[0][1]['input'], api['LAYOUT'])
                self.assertEqual(calls[2][0][-1], disk + 'p1')
                self.assertIn('--verify-passphrase', calls[3][0])
                self.assertIn('--fido2-with-user-presence=yes', calls[4][0])
                self.assertEqual(calls[-1][0], ('cryptsetup', 'open', disk + 'p2', 'cryptroot'))
                env['ancestry'] = lambda _: {'8:0'}
                calls.clear()
                with self.assertRaisesRegex(ValueError, 'Live boot disk'):
                    prepare(disk)
                self.assertEqual(calls, [])


if __name__ == '__main__':
    unittest.main()
