#!/usr/bin/env python3
import runpy
from pathlib import Path
import unittest

api = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'live/kekedepoly.py'))


class LiveEnrollment(unittest.TestCase):
    def test_resolves_whole_disk_or_explicit_luks_partition(self):
        plain = {'type': 'part', 'fstype': 'vfat', 'path': '/dev/sdb1'}
        secret = {'type': 'part', 'fstype': 'crypto_LUKS', 'path': '/dev/sdb2'}
        disk = {'type': 'disk', 'path': '/dev/sdb', 'children': [plain, secret]}
        self.assertEqual(api['select_volume'](disk), '/dev/sdb2')
        self.assertEqual(api['select_volume'](secret), '/dev/sdb2')
        for rows in ([plain], [secret, dict(secret, path='/dev/sdb3')]):
            with self.assertRaises(ValueError):
                api['select_volume'](dict(disk, children=rows))
        with self.assertRaises(ValueError):
            api['select_volume'](dict(secret, type='crypt'))

    def test_requires_one_usb_token(self):
        check = lambda p: p == '/dev/hidraw7'
        self.assertEqual(api['unique_usb_token']('/dev/hidraw7: test\n', check), '/dev/hidraw7')
        for listing in ('', '/dev/hidraw0: nonusb\n', '/dev/hidraw7: one\n/dev/hidraw8: two\n',
                        '/dev/hidraw7: one\nunexpected device\n'):
            with self.assertRaises(ValueError):
                api['unique_usb_token'](listing, check)


if __name__ == '__main__':
    unittest.main()
