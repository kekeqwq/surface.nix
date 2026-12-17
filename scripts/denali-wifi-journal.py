"""Project existing journal messages onto one completed Denali battery cycle.

Only constant event labels and times leave the process. No subscriptions, log
level changes, active network tests or access to the supplicant control socket.
"""

import argparse
import json
import re
import runpy
import socket
import subprocess
from collections import Counter
from itertools import pairwise
from pathlib import Path

wifi = runpy.run_path(str(Path(__file__).with_name('denali-wifi-recovery.py')))
LIMIT = 4096
# Match the kernel MESSAGE or the part *after* the exact device name. Never
# take output labels, addresses, reason strings, SSIDs or IDs from MESSAGE.
PLATFORM = {
    'wlan_l2_timeout': r'qcom-pcie 1c08000\.pcie: Timeout waiting for L2 entry!',
    'wlan_link_up': r'qcom-pcie 1c08000\.pcie: PCIe Gen\.\d+ x\d+ link up$',
    'qmi_delayed': r'ath12k_wifi7_pci 0004:01:00\.0: qmi dma allocation failed .*will try later with small size',
    'qmi_target_caps': r'ath12k_wifi7_pci 0004:01:00\.0: chip_id ',
    'qmi_mem_error': r'ath12k_wifi7_pci 0004:01:00\.0: (?:qmi failed to (?:alloc target|respond(?: fw)?) mem|Respond mem req failed)',
    'restart_timeout': r'ath12k_wifi7_pci 0004:01:00\.0: timeout while waiting for restart complete',
}
MLME = {
    'authenticate': r'authenticate with ', 'auth_tx': r'send auth to ', 'authenticated': r'authenticated$',
    'assoc_tx': r'associate with ', 'associated': r'associated$',
    'auth_timeout': r'authentication with \S+ timed out', 'assoc_timeout': r'association with \S+ timed out',
    'auth_denied': r'\S+ denied authentication ', 'assoc_denied': r'\S+ denied association ',
    'disconnected': r'(?:deauthenticated|disassociated) from ',
}
WPA = {
    # A wiphy event may reach more than one supplicant context and be
    # logged twice under the parent. Keep each timestamp, not the alpha2.
    'regdom_driver_world': r'CTRL-EVENT-REGDOM-CHANGE init=DRIVER type=WORLD$',
    'regdom_driver_country': r'CTRL-EVENT-REGDOM-CHANGE init=DRIVER type=COUNTRY alpha2=[A-Z]{2}$',
    'channels_6ghz_enabled': r'Channel list changed: 6 GHz was enabled$',
    'scan_6ghz_only_requested': r'Triggering 6GHz-only scan$',
    'supplicant_auth': r'SME: Trying to authenticate with ', 'supplicant_assoc': r'Trying to associate with ',
    'supplicant_associated': r'Associated with ', 'supplicant_keys': r'WPA: Key negotiation completed with ',
    'supplicant_connected': r'CTRL-EVENT-CONNECTED - Connection to \S+ completed ',
    'supplicant_disconnected': r'CTRL-EVENT-DISCONNECTED ', 'scan_failed': r'CTRL-EVENT-SCAN-FAILED ',
    'supplicant_reject': r'CTRL-EVENT-(?:AUTH|ASSOC)-REJECT ',
}
NM_DEVICE = {
    'nm_prepare': r'state change: \S+ -> prepare ', 'nm_ip_config': r'state change: \S+ -> ip-config ',
    'nm_activated': r'Activation: successful, device activated\.$', 'nm_failed': r'state change: \S+ -> failed ',
    # Deliberately exclude the separate "(simulated signal)" form.
    'nm_scanning': r'supplicant interface state: \S+ -> scanning$',
    'nm_authenticating': r'supplicant interface state: \S+ -> authenticating$',
    'nm_associating': r'supplicant interface state: \S+ -> associating$',
    'nm_handshake': r'supplicant interface state: \S+ -> 4way_handshake$',
    'nm_completed': r'supplicant interface state: \S+ -> completed$',
    'nm_assoc_timeout': r'Activation: \(wifi\) association took too long',
}
DHCP = {
    'dhcp4_begin': r'activation: beginning transaction ',
    'dhcp4_lease_acd_pending': r'state changed new lease, .*acd pending$',
    'dhcp4_lease_acd_conflict': r'state changed new lease, .*acd conflict$',
    'dhcp4_lease_notice': r'state changed new lease(?:, address=\S+)?$',
    'dhcp4_no_lease': r'state changed no lease', 'dhcp4_cancel': r'canceled DHCP transaction',
}
KERNEL = {*PLATFORM, *MLME}
LABELS = {'nm_wake', *KERNEL, *WPA, *NM_DEVICE, *DHCP}
NM_PREFIX = r'<(?:info|warn|error)> +\[[0-9]+\.[0-9]+\] '
WPA_PREFIX = r'[0-9]+\.[0-9]+: '
FAILURES = {'auth_timeout', 'assoc_timeout', 'auth_denied', 'assoc_denied', 'disconnected', 'supplicant_disconnected',
            'scan_failed', 'supplicant_reject', 'nm_failed', 'nm_assoc_timeout', 'dhcp4_lease_acd_conflict',
            'dhcp4_cancel', 'dhcp4_no_lease', 'qmi_mem_error', 'restart_timeout'}


def match(patterns, message):
    return next((label for label, pattern in patterns.items() if re.match(pattern, message)), None)


def kernel(row):
    # Only LOG_KERN, not userspace messages sent to /dev/kmsg.
    return row.get('_TRANSPORT') == 'kernel' and row.get('SYSLOG_FACILITY') == '0'


def classify(row, iface):
    message = row['MESSAGE']
    if not isinstance(message, str) or '\n' in message or '\r' in message:
        return None
    prefix = iface + ': '
    if kernel(row):
        return match(MLME, message[len(prefix):]) if message.startswith(prefix) else match(PLATFORM, message)
    if row.get('_TRANSPORT') not in ('stdout', 'journal', 'syslog'):
        return None
    origin = row.get('_SYSTEMD_UNIT'), row.get('_COMM')
    if origin == ('wpa_supplicant.service', 'wpa_supplicant'):
        message = re.sub('^' + WPA_PREFIX, '', message)
        return match(WPA, message[len(prefix):]) if message.startswith(prefix) else None
    if origin == ('NetworkManager.service', 'NetworkManager'):
        message = re.sub('^' + NM_PREFIX, '', message)
        if row.get('NM_DEVICE', iface) != iface:
            return None
        if message.startswith('manager: sleep: wake requested '):
            return 'nm_wake'
        for kind, patterns in [('device', NM_DEVICE), ('dhcp4', DHCP)]:
            prefix = f'{kind} ({iface}): '
            if message.startswith(prefix):
                return match(patterns, message[len(prefix):])
    return None


def printk_stamp(row):
    # journald-kmsg.c in systemd 262.2 writes both names from the same
    # /dev/kmsg field. On rc4 that field is printk's local_clock(), NOT
    # either journal receipt time or the nl80211 BOOTTIME time base.
    first = row.get('_SOURCE_MONOTONIC_TIMESTAMP')
    if (isinstance(first, str) and first == row.get('_SOURCE_BOOTTIME_TIMESTAMP')
            and re.fullmatch('[1-9][0-9]{0,19}', first)):
        return int(first)
    return None


def project(rows, iface, entry, exit_event):
    start, end = [int(edge['__MONOTONIC_TIMESTAMP']) for edge in (entry, exit_event)]
    edges, source_edges, events, sources = [], [], [], []
    for row in rows:
        if row['_BOOT_ID'] != entry['_BOOT_ID']:
            raise ValueError('cross-boot journal')
        when = row['__MONOTONIC_TIMESTAMP']
        if not isinstance(when, str) or not re.fullmatch('[0-9]+', when):
            raise ValueError('invalid journal time')
        stamp = int(when)
        if not start <= stamp <= end + wifi['WINDOW'] * 1000000:
            continue
        msg = row['MESSAGE']
        if kernel(row) and isinstance(msg, str) and msg.startswith('PM: suspend '):
            edges.append({k: row[k] for k in wifi['battery']['JOURNAL_FIELDS']})
            source_edges.append(printk_stamp(row))
        elif label := classify(row, iface):
            events.append([stamp - end, label])
            if label in KERNEL:
                sources.append((printk_stamp(row), label))
    if edges != [entry, exit_event]:
        raise ValueError('missing or ambiguous PM boundaries')
    # Be conservative about missing/reordered source times and suspend clock
    # semantics. Never fill a missing printk stamp with a journal timestamp.
    first, last = source_edges
    if (first is None or last is None or last <= first or abs(last - first - (end - start)) > 1000000
            or any(t is None or not first <= t <= last + wifi['WINDOW'] * 1000000 for t, _ in sources)
            or any(a[0] > b[0] for a, b in pairwise(sources))):
        return events, None
    return events, [[t - last, label] for t, label in sources]


def collect(after, last_sample, entry, exit_event):
    wifi['same_cycle'](after, last_sample)
    index, _ = wifi['identify']()
    iface = socket.if_indextoname(index)
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,15}', iface):
        raise ValueError('unexpected interface')
    name = re.escape(iface)
    pattern = (rf'^(?:PM: suspend (?:entry|exit)|{"|".join(PLATFORM.values())}'
               rf'|{name}: (?:{"|".join(MLME.values())})|(?:{WPA_PREFIX})?{name}: (?:{"|".join(WPA.values())})'
               rf'|(?:{NM_PREFIX})?(?:manager: sleep: wake requested '
               rf'|device \({name}\): (?:{"|".join(NM_DEVICE.values())})'
               rf'|dhcp4 \({name}\): (?:{"|".join(DHCP.values())})))')
    fields = ','.join((*wifi['battery']['JOURNAL_FIELDS'], '_SYSTEMD_UNIT', '_COMM', '_TRANSPORT', 'NM_DEVICE',
                       'SYSLOG_FACILITY', '_SOURCE_MONOTONIC_TIMESTAMP', '_SOURCE_BOOTTIME_TIMESTAMP'))
    cmd = ['journalctl', '--boot=0', '--reverse', '--no-pager', '--quiet', '--output=json', '--output-fields=' + fields,
           '--case-sensitive=yes', '--grep=' + pattern, '--lines=' + str(LIMIT + 1), '_TRANSPORT=kernel', '+',
           '_SYSTEMD_UNIT=wpa_supplicant.service', '+', '_SYSTEMD_UNIT=NetworkManager.service']
    output = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            check=True, timeout=20).stdout.splitlines()
    if len(output) > LIMIT:
        raise ValueError('refuse a possibly truncated journal')
    # Restore journal order even for ties, not alphabetical order by label.
    events = project((json.loads(line) for line in reversed(output)), iface, entry, exit_event)
    wifi['same_cycle'](after, last_sample)
    if wifi['identify']()[0] != index or socket.if_indextoname(index) != iface:
        raise ValueError('interface changed')
    return events


def validate(events, lower):
    if not isinstance(events, list) or len(events) > LIMIT:
        raise ValueError('bad event list')
    for event in events:
        if not isinstance(event, list) or len(event) != 2:
            raise ValueError('bad event shape')
        delta, label = event
        if type(delta) is not int or not lower <= delta <= wifi['WINDOW'] * 1000000 or label not in LABELS:
            raise ValueError('bad event or offset')
        lower = delta


def summarize(events, sources, entry, exit_event):
    lower = int(entry['__MONOTONIC_TIMESTAMP']) - int(exit_event['__MONOTONIC_TIMESTAMP'])
    validate(events, lower)
    if sources is not None:
        validate(sources, lower - 1000000)
        if [k for _, k in sources] != [k for _, k in events if k in KERNEL]:
            raise ValueError('mismatched printk timeline')
    seen = Counter(label for delta, label in events if delta >= 0)
    # Never splice the earliest auth with the last association or treat a
    # pending/conflicting lease as an activation. Preserve repeated events.
    milestones = ('nm_wake', 'nm_scanning', 'authenticate', 'authenticated', 'associated', 'supplicant_connected',
                  'nm_completed', 'dhcp4_begin', 'dhcp4_lease_notice', 'nm_activated')
    return {'not_seen_after_exit': [event for event in milestones if not seen[event]],
            'repeated_after_exit': sorted(k for k, count in seen.items() if count > 1),
            'errors_or_disconnects_after_exit': sorted(FAILURES.intersection(seen)),
            'events_us_from_pm_exit': events, 'printk_us_from_kernel_pm_exit': sources}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cycle', type=Path, help='completed battery JSONL')
    parser.add_argument('--replay', type=Path, help='offline, previously minimized event JSON only')
    args = parser.parse_args()
    try:
        after, entry, exit_event, last_sample, digest = wifi['cycle_data'](args.cycle)
        if args.replay:
            receipt = json.loads(args.replay.read_bytes())
            if receipt['cycle_sha256'] != digest:
                raise ValueError('different cycle')
            events, sources = receipt['events_us_from_pm_exit'], receipt['printk_us_from_kernel_pm_exit']
        else:
            events, sources = collect(after, last_sample, entry, exit_event)
        report = summarize(events, sources, entry, exit_event)
        print(json.dumps({'cycle_sha256': digest, **report}, indent=2))
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, OverflowError, subprocess.SubprocessError):
        # Raw journal messages and private arguments must not escape in errors either.
        parser.exit(2, 'Wi-Fi timeline unavailable: check cycle, boot, journal permissions and PM boundaries.\n')


if __name__ == '__main__':
    main()
