"""Synthetic journal and CLI replay. No real credentials, radio, journal or clock waits."""

import hashlib
import io
import json
import re
import runpy
import socket
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

here = Path(__file__).resolve().parent
api = runpy.run_path(str(here.parent / 'scripts/denali-wifi-journal.py'))
receipt = runpy.run_path(str(here / 'denali-battery-cycle.py'))['receipt']
entry, leave = receipt()[2:4]
iface = 'wifi.9'
SECRET = 'private-do-not-copy'
END = int(leave['__MONOTONIC_TIMESTAMP'])
KERNEL = {'_TRANSPORT': 'kernel', 'SYSLOG_FACILITY': '0'}
WPA = {'_TRANSPORT': 'stdout', '_SYSTEMD_UNIT': 'wpa_supplicant.service', '_COMM': 'wpa_supplicant'}
NM = {'_TRANSPORT': 'journal', '_SYSTEMD_UNIT': 'NetworkManager.service', '_COMM': 'NetworkManager'}


def event(delta, message, origin=KERNEL, source=None):
    row = {**leave, **origin, 'MESSAGE': message, '__MONOTONIC_TIMESTAMP': str(END + delta)}
    if source is not None:
        # Origin clock is deliberately NOT the journal, BOOTTIME, or realtime.
        row.update(_SOURCE_MONOTONIC_TIMESTAMP=str(400000000 + source),
                   _SOURCE_BOOTTIME_TIMESTAMP=str(400000000 + source))
    return row


def journal():
    return [event(-2900000, entry['MESSAGE'], source=-2910000) | entry,
            event(-200000, 'qcom-pcie 1c08000.pcie: Timeout waiting for L2 entry! LTSSM: 0x11', source=-2100000),
            event(-200000, 'qcom-pcie 1c08000.pcie: PCIe Gen.3 x2 link up', source=-890000),
            event(-199900, 'ath12k_wifi7_pci 0004:01:00.0: qmi dma allocation failed (7274496 B type 1), '
                  'will try later with small size', source=-621000),
            event(-199800, 'ath12k_wifi7_pci 0004:01:00.0: chip_id ' + SECRET, source=-561000),
            event(0, leave['MESSAGE'], source=0),
            event(10000, '<info>  [123.4331] manager: sleep: wake requested (sleeping: yes  enabled: yes)', NM),
            event(520000, f'device ({iface}): supplicant interface state: disconnected -> scanning', NM),
            event(15000000, f'23.123456: {iface}: SME: Trying to authenticate with {SECRET}', WPA),
            event(15020000, f'{iface}: authenticate with {SECRET} (local address={SECRET})', source=15010000),
            event(15025000, f'{iface}: send auth to {SECRET} (try 1/3)', source=15020000),
            event(15026000, f'{iface}: authenticated', source=15024000),
            event(15031000, f'{iface}: Trying to associate with {SECRET}', WPA),
            event(15032000, f'{iface}: associate with {SECRET} (try 1/3)', source=15031000),
            event(15040000, f'{iface}: associated', source=15039000),
            event(15050000, f'{iface}: Associated with {SECRET}', WPA),
            event(15060000, f'{iface}: WPA: Key negotiation completed with {SECRET}', WPA),
            event(15070000, f'{iface}: CTRL-EVENT-CONNECTED - Connection to {SECRET} completed [id=9]', WPA),
            event(15080000, f'<info>  [55.0000] device ({iface}): supplicant interface state: 4way_handshake -> completed', NM),
            event(15090000, f'device ({iface}): state change: config -> ip-config (reason {SECRET})', NM),
            event(15100000, f'dhcp4 ({iface}): activation: beginning transaction (timeout in 45 seconds)', NM),
            event(16790000, f'dhcp4 ({iface}): state changed new lease, address={SECRET}, acd pending', NM),
            event(17000000, f'dhcp4 ({iface}): state changed new lease, address={SECRET}', NM),
            event(18000000, f'device ({iface}): Activation: successful, device activated.', NM)]


def analyze(rows):
    return api['summarize'](*api['project'](rows, iface, entry, leave), entry, leave)


class Journal(unittest.TestCase):
    def test_different_clocks_and_no_private_values(self):
        result = analyze(journal())
        events = result['events_us_from_pm_exit']
        self.assertEqual(events[:4], [[-200000, 'wlan_l2_timeout'], [-200000, 'wlan_link_up'],
                                      [-199900, 'qmi_delayed'], [-199800, 'qmi_target_caps']])
        self.assertEqual(result['printk_us_from_kernel_pm_exit'][2:4], [[-621000, 'qmi_delayed'], [-561000, 'qmi_target_caps']])
        self.assertEqual(result['printk_us_from_kernel_pm_exit'][-1], [15039000, 'associated'])
        self.assertEqual([k for _, k in events[4:]], ['nm_wake', 'nm_scanning', 'supplicant_auth', 'authenticate',
                         'auth_tx', 'authenticated', 'supplicant_assoc', 'assoc_tx', 'associated', 'supplicant_associated',
                         'supplicant_keys', 'supplicant_connected', 'nm_completed', 'nm_ip_config', 'dhcp4_begin',
                         'dhcp4_lease_acd_pending', 'dhcp4_lease_notice', 'nm_activated'])
        self.assertFalse(result['not_seen_after_exit'] or result['errors_or_disconnects_after_exit'])
        for token in (SECRET, iface, 'thisboot', 'Connection to', 'address='):
            self.assertNotIn(token, json.dumps(result))

    def test_driver_regdom_receipts_are_not_scan_boundaries(self):
        prefix = f'{iface}: CTRL-EVENT-REGDOM-CHANGE init='
        country = prefix + 'DRIVER type=COUNTRY alpha2=ZZ'
        enabled = 'Channel list changed: 6 GHz was enabled'
        records = [
            event(289816, prefix + 'DRIVER type=WORLD', WPA),
            event(289971, 'p2p-dev-test: ' + enabled, WPA),
            event(290009, iface + ': ' + enabled, WPA),
            event(290029, prefix + 'DRIVER type=WORLD', WPA),
            event(7526920, country, WPA), event(7527437, '23.456: ' + country, WPA),
            event(7527440, country, NM), event(7527450, country + ' ' + SECRET, WPA),
            event(7527460, prefix + 'COUNTRY_IE type=COUNTRY alpha2=ZZ', WPA),
            event(7527470, prefix + 'USER type=COUNTRY alpha2=ZZ', WPA),
        ]
        rows = journal()
        result = analyze([*rows[:7], *records, *rows[8:]])
        self.assertEqual(result['events_us_from_pm_exit'][5:10], [
            [289816, 'regdom_driver_world'], [290009, 'channels_6ghz_enabled'],
            [290029, 'regdom_driver_world'], [7526920, 'regdom_driver_country'],
            [7527437, 'regdom_driver_country']])
        self.assertEqual(result['repeated_after_exit'], ['regdom_driver_country', 'regdom_driver_world'])
        self.assertIn('nm_scanning', result['not_seen_after_exit'])
        self.assertFalse(result['errors_or_disconnects_after_exit'])
        self.assertEqual(result['printk_us_from_kernel_pm_exit'], analyze(rows)['printk_us_from_kernel_pm_exit'])
        for token in ('alpha2', 'ZZ', SECRET, iface, 'scan_6ghz_only_requested'):
            self.assertNotIn(token, json.dumps(result))
        requested = event(8000000, f'{iface}: Triggering 6GHz-only scan', WPA)
        self.assertEqual(api['classify'](requested, iface), 'scan_6ghz_only_requested')

    def test_no_printk_conversion_if_sources_missing_conflicting_or_inconsistent(self):
        for i, replacement in [(1, {'_SOURCE_MONOTONIC_TIMESTAMP': None}), (5, {'_SOURCE_BOOTTIME_TIMESTAMP': '7'}),
                               (0, event(-2900000, entry['MESSAGE'], source=-13000000) | entry),
                               (3, event(-199900, journal()[3]['MESSAGE'], source=-2300000))]:
            rows = journal()
            rows[i].update(replacement)
            result = analyze(rows)
            self.assertIsNone(result['printk_us_from_kernel_pm_exit'])
            self.assertEqual(result['events_us_from_pm_exit'], analyze(journal())['events_us_from_pm_exit'])

    def test_retries_failures_and_no_stitched_timeline(self):
        rows = journal()[:11]
        rows.extend([event(15300000, f'{iface}: send auth to {SECRET} (try 2/3)'),
                     event(15800000, f'{iface}: authentication with {SECRET} timed out'),
                     event(15830000, f'{iface}: CTRL-EVENT-AUTH-REJECT {SECRET}', WPA),
                     event(17000000, f'dhcp4 ({iface}): state changed new lease, address={SECRET}, acd conflict', NM),
                     event(24000000, f'<warn>  [9.0123] device ({iface}): Activation: (wifi) association took too long', NM)])
        report = analyze(rows)
        self.assertEqual(report['repeated_after_exit'], ['auth_tx'])
        self.assertEqual(report['errors_or_disconnects_after_exit'], ['auth_timeout', 'dhcp4_lease_acd_conflict',
                                                                      'nm_assoc_timeout', 'supplicant_reject'])
        self.assertIn('dhcp4_lease_notice', report['not_seen_after_exit'])
        self.assertIn('nm_activated', report['not_seen_after_exit'])
        self.assertNotIn('duration', json.dumps(report))

    def test_origin_interface_simulated_signal_and_exact_window(self):
        base = journal()[:6]
        result = analyze([event(-2900001, f'{iface}: associated'), *base,
                          event(1, f'{iface}: associated', KERNEL | {'SYSLOG_FACILITY': '1'}),
                          event(2, f'{iface}: associated', WPA), event(3, f'{iface}: authenticated\n{SECRET}'),
                          event(4, f'{iface}: Associated with {SECRET}', WPA | {'_COMM': 'other'}),
                          event(5, f'device ({iface}): Activation: successful, device activated.', NM | {'NM_DEVICE': 'other'}),
                          event(6, 'wifiX9: associated'), event(7, 'qcom-pcie 1bf8000.pcie: PCIe Gen.4 x4 link up'),
                          event(8, f'device ({iface}): supplicant interface state: x -> completed (simulated signal)', NM),
                          event(9, None), event(10, [11, 22]), event(11, 'other: ' + iface + ': associated'),
                          event(60000000, f'{iface}: associated'), event(60000001, f'{iface}: authenticated')])
        self.assertEqual(result['events_us_from_pm_exit'][4:], [[60000000, 'associated']])
        self.assertIn('authenticated', result['not_seen_after_exit'])
        self.assertNotIn('associated', result['not_seen_after_exit'])

    def test_require_original_pm_edges(self):
        good = journal()
        for rows in (good[1:], good[:5], [good[0], *good], good + [good[5]],
                     [good[0] | {'__REALTIME_TIMESTAMP': '10'}, *good[1:]],
                     [*good, good[-1] | {'_BOOT_ID': 'another'}], [*good, good[-1] | {'__MONOTONIC_TIMESTAMP': -5}],
                     [good[0] | {'SYSLOG_FACILITY': '3'}, *good[1:]]):
            with self.assertRaises(ValueError):
                analyze(rows)
        report = analyze([good[0], good[5]])
        self.assertFalse(report['events_us_from_pm_exit'])
        self.assertIn('supplicant_connected', report['not_seen_after_exit'])

    def test_validate_replay_labels_order_and_bounds(self):
        for bad in ([[0, SECRET]], [[-2900001, 'authenticate']], [[60000001, 'authenticate']], [[True, 'authenticated']],
                    [[500, 'associated'], [30, 'authenticated']], [[500, 'authenticated', SECRET]], None, {}):
            with self.assertRaises(ValueError):
                api['summarize'](bad, None, entry, leave)
        with self.assertRaises(ValueError):
            api['summarize']([[1, 'authenticated']], [[1, 'nm_activated']], entry, leave)

    def test_bounded_journal_query_and_offline_replay(self):
        def fake_run(cmd, **kwargs):
            self.assertEqual(cmd[0], 'journalctl')
            for flag in ('--boot=0', '--reverse', '--quiet', '--case-sensitive=yes', '--lines=4097'):
                self.assertIn(flag, cmd)
            self.assertNotIn('--follow', cmd)
            self.assertEqual(kwargs['stderr'], subprocess.DEVNULL)
            self.assertLessEqual(kwargs['timeout'], 20)
            pattern, = [x[7:] for x in cmd if x.startswith('--grep=')]
            self.assertFalse(re.search(pattern, 'wifiX9: associated'))
            self.assertFalse(re.search(pattern, f'{iface}: Some other log {SECRET}'))
            for msg in ('CTRL-EVENT-REGDOM-CHANGE init=DRIVER type=WORLD',
                        'CTRL-EVENT-REGDOM-CHANGE init=DRIVER type=COUNTRY alpha2=ZZ',
                        'Channel list changed: 6 GHz was enabled', 'Triggering 6GHz-only scan'):
                self.assertRegex(f'{iface}: {msg}', pattern)
                self.assertNotRegex(f'{iface}: {msg} {SECRET}', pattern)
            for row in journal():
                self.assertRegex(row['MESSAGE'], pattern)
            return Mock(stdout=b'\n'.join(json.dumps(row).encode() for row in reversed(journal())))

        with tempfile.TemporaryDirectory() as tmp:
            cycle = Path(tmp) / 'cycle.jsonl'
            saved = Path(tmp) / 'events.json'
            cycle.write_text('\n'.join(map(json.dumps, receipt())))
            live = io.StringIO()
            same = Mock()
            with (patch.dict(api['wifi'], same_cycle=same, identify=lambda: (8, 4)),
                  patch.object(socket, 'if_indextoname', return_value=iface),
                  patch.object(subprocess, 'run', side_effect=fake_run) as run,
                  patch.object(sys, 'argv', ['test', str(cycle)]), redirect_stdout(live)):
                api['main']()
            self.assertEqual(run.call_count, 1)
            self.assertEqual(same.call_count, 2)
            data = analyze(journal()) | {'cycle_sha256': hashlib.sha256(cycle.read_bytes()).hexdigest()}
            self.assertEqual(json.loads(live.getvalue()), data)
            saved.write_text(json.dumps(data | {'not_seen_after_exit': [SECRET], 'unused': SECRET}))
            replay = io.StringIO()
            with (patch.dict(api['wifi'], same_cycle=Mock(side_effect=AssertionError)),
                  patch.object(subprocess, 'run', side_effect=AssertionError), redirect_stdout(replay),
                  patch.object(sys, 'argv', ['test', str(cycle), '--replay', str(saved)])):
                api['main']()
                self.assertEqual(json.loads(replay.getvalue()), data)
                cycle.write_text(cycle.read_text() + '\n')
                with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                    api['main']()

    def test_closed_on_interface_change_truncation_and_missing_permissions(self):
        for error in (PermissionError(SECRET), subprocess.TimeoutExpired(SECRET, 1),
                      Mock(stdout=(SECRET.encode() + b'\n') * 4097), Mock(stdout=SECRET.encode()),
                      Mock(stdout=b'\n'.join(json.dumps(row).encode() for row in reversed(journal())))):
            output = io.StringIO()
            with (patch.dict(api['wifi'], same_cycle=Mock(), identify=Mock(side_effect=[(8, 4), (9, 4)])),
                  patch.object(socket, 'if_indextoname', return_value=iface),
                  patch.object(subprocess, 'run', side_effect=[error]),
                  patch.object(Path, 'read_bytes', return_value=b'\n'.join(json.dumps(row).encode() for row in receipt())),
                  patch.object(sys, 'argv', ['test', 'synthetic']), redirect_stdout(output), redirect_stderr(output),
                  self.assertRaises(SystemExit) as rc):
                api['main']()
            self.assertEqual(rc.exception.code, 2)
            self.assertNotIn(SECRET, output.getvalue())
            self.assertNotIn('events_us', output.getvalue())


if __name__ == '__main__':
    unittest.main()
