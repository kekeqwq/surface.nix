"""Synthetic local netlink replies and battery receipts. Never talk to a radio."""

import hashlib
import io
import json
import os
import runpy
import socket
import struct
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

here = Path(__file__).resolve().parent
receipt = runpy.run_path(str(here / 'denali-battery-cycle.py'))['receipt']
api = runpy.run_path(str(here.parent / 'scripts/denali-wifi-recovery.py'))
main = api['main']
ns = main.__globals__
EXIT_US = 112900000
DIGEST = 'a' * 64
SECRET = b'private-do-not-print'


def markers():
    # PM exit MONOTONIC 112.9, BOOTTIME 1912.9. Deliberately much later
    # observation and lease refresh, neither of which is the creation time.
    return {'cycle_sha256': DIGEST, 'begin': {'mono_s': 901, 'boot_s': 2701},
            'end': {'mono_s': 901.01, 'boot_s': 2701.01}, 'assoc_boot_ns': 1929400000000,
            'ipv4_created_cs': 13111, 'ipv4_updated_cs': 82122}


def correlate(**changes):
    return api['correlate'](receipt()[4], EXIT_US, 173, DIGEST, markers() | changes)


def attr(kind, value):
    return struct.pack('=HH', len(value) + 4, kind) + value + b'\0' * (-len(value) % 4)


def msg(kind, content=b'', flags=0, seq=1, port=9):
    return struct.pack('=IHHII', len(content) + 16, kind, flags, seq, port) + content


def address(index=4, scope=0, valid=300, family=socket.AF_INET):
    head = struct.pack('=BBBBI', family, 24, 0, scope, index)
    return head + attr(2, SECRET) + attr(6, struct.pack('=IIII', 30, valid, 13111, 82122))


def peers(*, mask=130, flags=130, dev=4):
    info = attr(17, struct.pack('=II', mask, flags)) + attr(42, struct.pack('=Q', 1929400000000))
    return struct.pack('=BBH', 19, 1, 0) + attr(3, struct.pack('=I', dev)) + attr(6, SECRET) + attr(0x8015, info)


def generic(stations, mode=2):
    family = struct.pack('=BBH', 1, 2, 0) + attr(1, struct.pack('=H', 44)) + attr(2, b'nl80211\0')
    iface = struct.pack('=BBH', 7, 1, 0) + attr(3, struct.pack('=I', 4)) + attr(5, struct.pack('=I', mode))
    return [[family], [iface], stations]


class WirelessMarkers(unittest.TestCase):
    def test_dual_clock_and_creation_not_renewal(self):
        data = correlate()
        self.assertEqual(data, {'association_after_exit_s': 16.5, 'ipv4_creation_after_exit_approx_s': 18.21,
                                'ipv4_after_association_approx_s': 1.71, 'observed_after_exit_s': 788.11, 'flags': []})
        self.assertEqual(data, correlate(ipv4_updated_cs=13111))
        after = receipt()[4]
        after['boot_s'] += 120
        m = markers()
        for k in ('begin', 'end'):
            m[k]['boot_s'] += 120
        m['assoc_boot_ns'] += 120000000000
        self.assertEqual(api['correlate'](after, EXIT_US, 173, DIGEST, m), data)

    def test_scan_is_a_separate_boottime_marker(self):
        data = correlate(nm_last_scan_boot_ms=1929142)
        self.assertEqual(data['nm_last_scan_after_exit_s'], 16.242)
        self.assertEqual(data['association_after_nm_last_scan_s'], 0.258)
        self.assertEqual(data['flags'], [])
        data = correlate(nm_last_scan_boot_ms=1929142, assoc_boot_ns=None)
        self.assertIsNone(data['association_after_nm_last_scan_s'])
        self.assertEqual(data['nm_last_scan_after_exit_s'], 16.242)
        for value, flag in [(None, 'no_nm_last_scan'), (-1, 'no_nm_last_scan'),
                            (1912800, 'nm_last_scan_outside_first_minute'),
                            (1980000, 'nm_last_scan_outside_first_minute'),
                            (1930000, 'nm_last_scan_after_association')]:
            data = correlate(nm_last_scan_boot_ms=value)
            self.assertIn(flag, data['flags'])
            self.assertIsNone(data['association_after_nm_last_scan_s'])
            self.assertEqual(data['ipv4_after_association_approx_s'], 1.71)
        for value in (0, False, -1.0, 1500.0, 2701011, -2, 'x'):
            with self.assertRaises(ValueError):
                correlate(nm_last_scan_boot_ms=value)

    def test_nm_reads_one_property_without_starting_service_or_scan(self):
        path = b'o "/org/freedesktop/NetworkManager/Devices/4"\n'
        with (patch.object(socket, 'if_indextoname', return_value='test0'),
              patch.object(subprocess, 'run', side_effect=[Mock(stdout=path), Mock(stdout=b'x 1929142\n')]) as run):
            self.assertEqual(api['nm_last_scan'](4), 1929142)
            cmd, prop = [call.args[0] for call in run.call_args_list]
            self.assertEqual(cmd[-3:], ['GetDeviceByIpIface', 's', 'test0'])
            self.assertEqual(prop[-2:], ['org.freedesktop.NetworkManager.Device.Wireless', 'LastScan'])
            for args in (cmd, prop):
                self.assertIn('--auto-start=no', args)
                self.assertNotIn('RequestScan', args)
        for fake in ([Mock(stdout=SECRET)], [Mock(stdout=path), Mock(stdout=b'x 100\n' + SECRET)],
                     [FileNotFoundError()], [subprocess.TimeoutExpired('busctl', 1)]):
            with (patch.object(socket, 'if_indextoname', return_value='test0'),
                  patch.object(subprocess, 'run', side_effect=fake)):
                self.assertIsNone(api['nm_last_scan'](4))

    def test_stale_or_later_association_is_not_first_connect(self):
        for value in (110000000000, 1912899999999, 1972900000001, 2100100000000):
            data = correlate(assoc_boot_ns=value)
            self.assertIsNone(data['association_after_exit_s'])
            self.assertEqual(data['flags'], ['latest_association_outside_first_minute'])
            self.assertIsNone(data['ipv4_after_association_approx_s'])
            self.assertEqual(data['ipv4_creation_after_exit_approx_s'], 18.21)

    def test_no_ip_no_assoc_and_reused_address(self):
        data = correlate(ipv4_created_cs=None, ipv4_updated_cs=None)
        self.assertEqual(data['flags'], ['no_current_ipv4'])
        self.assertEqual(data['association_after_exit_s'], 16.5)
        self.assertIsNone(data['ipv4_after_association_approx_s'])
        self.assertEqual(correlate(assoc_boot_ns=None)['flags'], ['no_current_authorized_station'])
        for cs in (100, 17291):
            data = correlate(ipv4_created_cs=cs)
            self.assertIsNone(data['ipv4_creation_after_exit_approx_s'])
            self.assertEqual(data['flags'], ['ipv4_creation_outside_first_minute'])
        data = correlate(ipv4_created_cs=11300)
        self.assertEqual(data['flags'], ['ipv4_predates_latest_association_or_clock_skew'])
        self.assertIsNone(data['ipv4_after_association_approx_s'])

    def test_invalid_and_wrapped_markers(self):
        for bad in [{'cycle_sha256': 'other'}, {'assoc_boot_ns': True}, {'assoc_boot_ns': 0},
                    {'assoc_boot_ns': 2702000000000}, {'ipv4_created_cs': 0}, {'ipv4_created_cs': 13111.0},
                    {'ipv4_updated_cs': 13110}, {'ipv4_updated_cs': 99000}, {'ipv4_updated_cs': None},
                    {'ipv4_created_cs': None}, {'ipv4_updated_cs': 2**32},
                    {'begin': {'mono_s': 43000000, 'boot_s': 43001800},
                     'end': {'mono_s': 43000001, 'boot_s': 43001801}}]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                correlate(**bad)

    def test_slow_or_early_read_and_missed_suspend(self):
        for bad in [{'begin': {'mono_s': 172.9, 'boot_s': 1972.9}},
                    {'begin': {'mono_s': 900, 'boot_s': 2699}}, {'end': {'mono_s': 901.01, 'boot_s': 2702}},
                    {'end': {'mono_s': 908, 'boot_s': 2708}}, {'end': {'mono_s': 900, 'boot_s': 2700}},
                    {'begin': {'mono_s': float('nan'), 'boot_s': float('inf')}}]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                correlate(**bad)
        with self.assertRaises(ValueError):
            api['check_time'](receipt()[4], {'mono_s': 173.1, 'boot_s': 1973.1}, 174)

    def test_validate_running_boot_and_counters(self):
        after = receipt()[4]
        readings = [after['boot_id'], '1', '0']
        now = markers()['begin']
        with (patch.object(os, 'uname', return_value=Mock(release=after['kernel'])),
              patch.object(os.path, 'realpath', return_value=after['booted']),
              patch.dict(api['battery'], clock=lambda: now)):
            with patch.object(Path, 'read_text', side_effect=readings):
                self.assertEqual(api['same_cycle'](after, 173), now)
            for bad in [['wrong-boot'], [after['boot_id'], '2'], [after['boot_id'], '1', '1']]:
                with patch.object(Path, 'read_text', side_effect=bad), self.assertRaises(ValueError):
                    api['same_cycle'](after, 173)
            for field in ('current', 'booted', 'kernel'):
                with patch.object(Path, 'read_text', side_effect=readings), self.assertRaises(ValueError):
                    api['same_cycle'](after | {field: 'other'}, 173)

    def test_detect_concurrent_carrier_or_interface_change(self):
        for changed in ((5, 4), (4, 6)):
            with (patch.dict(ns, identify=Mock(side_effect=[(4, 4), changed]),
                             same_cycle=Mock(return_value=markers()['begin']),
                             station=Mock(return_value=1929400000000), ipv4=Mock(return_value=(13111, 82122)),
                             nm_last_scan=Mock(return_value=None)),
                  self.assertRaisesRegex(ValueError, 'carrier')):
                api['collect'](receipt()[4], 173, DIGEST)

    def test_station_identity_authorization_and_ambiguity(self):
        for stations, expected in [([peers()], 1929400000000), ([], None), ([peers(mask=2)], None),
                                   ([peers(flags=128)], None), ([peers(flags=2)], None)]:
            with patch.dict(ns, replies=Mock(side_effect=generic(stations))):
                self.assertEqual(api['station'](4), expected)
        for responses in (generic([peers(dev=7)]), generic([peers(), peers()]), generic([], mode=3)):
            with patch.dict(ns, replies=Mock(side_effect=responses)), self.assertRaises(ValueError):
                api['station'](4)

    def test_ipv4_scope_interface_lifetime_and_ambiguity(self):
        other = [address(scope=253), address(index=5), address(family=socket.AF_INET6), address(valid=0)]
        for values, expected in [(other, (None, None)), ([*other, address()], (13111, 82122))]:
            with patch.dict(ns, replies=Mock(return_value=values)):
                self.assertEqual(api['ipv4'](4), expected)
        with patch.dict(ns, replies=Mock(return_value=[address(), address()])), self.assertRaises(ValueError):
            api['ipv4'](4)

    def test_netlink_bounds(self):
        parse = api['attribute']
        for bad in (b'', b'x', struct.pack('=HH', 0, 1), attr(1, SECRET)[:-1], attr(1, b'') * 2, attr(2, SECRET)):
            with self.subTest(length=len(bad)), self.assertRaises((ValueError, struct.error)):
                parse(bad, 1)
        self.assertEqual(parse(attr(1, b'a') + attr(2, b'b'), 2), b'b')

    def test_multipart_progress_sequence_sender_and_truncation(self):
        done = msg(3, struct.pack('=i', 0))
        data = msg(20, address(), flags=2)
        with patch.object(socket, 'AF_NETLINK', 16, create=True), patch.object(socket, 'socket') as constructor:
            sock = constructor.return_value.__enter__.return_value
            sock.getsockname.return_value = (9, 0)
            sock.recvmsg.side_effect = [(data, [], 0, (0, 0)), (done, [], 0, (0, 0))]
            self.assertEqual(list(api['replies'](0, 22, 20, b'', dump=True)), [address()])
            sock.sendto.assert_called_once_with(struct.pack('=IHHII', 16, 22, 0x301, 1, 0), (0, 0))
            for packet, flags, pid in [(data + done, 0, 3), (data, socket.MSG_TRUNC, 0), (data[:-1], 0, 0),
                                       (msg(20, flags=16), 0, 0), (msg(20, seq=2), 0, 0),
                                       (msg(20, port=7), 0, 0), (msg(2), 0, 0), (done + data, 0, 0),
                                       (msg(3, struct.pack('=i', -1)), 0, 0)]:
                sock.recvmsg.side_effect = [(packet, [], flags, (pid, 0))]
                with self.assertRaises(ValueError):
                    list(api['replies'](0, 22, 20, b'', dump=True))
            sock.recvmsg.side_effect = [(data, [], 0, (0, 0))] * 16
            with self.assertRaisesRegex(ValueError, 'limit'):
                list(api['replies'](0, 22, 20, b'', dump=True))

    def test_cli_only_emits_timing_and_replays_without_hardware(self):
        with tempfile.TemporaryDirectory() as tmp:
            cycle = Path(tmp) / 'synthetic.jsonl'
            report = Path(tmp) / 'markers.json'
            rows = receipt()
            rows[3]['__REALTIME_TIMESTAMP'] = '5'
            cycle.write_text('\n'.join(map(json.dumps, rows)))
            stdout = io.StringIO()
            fake = Mock(side_effect=[*generic([peers()]), [address()]])
            stamps = Mock(side_effect=[markers()['begin'], markers()['end']])
            argv = ['test', str(cycle)]
            with (patch.dict(ns, same_cycle=stamps, identify=lambda: (4, 4), replies=fake, nm_last_scan=lambda _: 1929142),
                  patch.object(sys, 'argv', argv), redirect_stdout(stdout)):
                main()
            data = json.loads(stdout.getvalue())
            self.assertNotIn(SECRET.decode(), stdout.getvalue())
            digest = hashlib.sha256(cycle.read_bytes()).hexdigest()
            self.assertEqual(data.pop('markers'), markers() | {'cycle_sha256': digest, 'nm_last_scan_boot_ms': 1929142})
            self.assertEqual(data, correlate(nm_last_scan_boot_ms=1929142))
            self.assertEqual(fake.call_count, 4)
            report.write_text(stdout.getvalue())
            replay = io.StringIO()
            with (patch.object(sys, 'argv', [*argv, '--replay', str(report)]),
                  patch.dict(ns, collect=Mock(side_effect=AssertionError)), redirect_stdout(replay)):
                main()
                cycle.write_text(cycle.read_text() + '\n')
                with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as rc:
                    main()
                self.assertEqual(rc.exception.code, 2)
            self.assertEqual(json.loads(replay.getvalue()), data)

    def test_reject_incomplete_or_wrong_pm_cycle_before_query(self):
        for rows in (receipt()[:-1], receipt()[:4], receipt()):
            if len(rows) == 7:
                rows[3]['_BOOT_ID'] = 'old-boot'
            with (patch.object(sys, 'argv', ['test', 'fake']), patch.dict(ns, collect=Mock(side_effect=AssertionError)),
                  patch.object(Path, 'read_bytes', return_value=b'\n'.join(json.dumps(r).encode() for r in rows)),
                  redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as rc):
                main()
            self.assertEqual(rc.exception.code, 2)


if __name__ == '__main__':
    unittest.main()
