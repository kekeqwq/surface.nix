"""Read the surviving WCN7850 association and IPv4 creation markers after a Denali deep cycle.

Run once after the last battery follow-up. No scans, connection changes, network
probes or journal export. These are not first-connect or reachability tests.
"""

import argparse
import hashlib
import json
import math
import os
import re
import runpy
import socket
import struct
import subprocess
from pathlib import Path

battery = runpy.run_path(str(Path(__file__).with_name('denali-battery-cycle.py')))
WLAN = Path('/sys/bus/pci/devices/0004:01:00.0')
NETLINK_ROUTE, NETLINK_GENERIC, GENL_ID_CTRL = 0, 16, 16
NL80211_CMD_GET_INTERFACE, NL80211_CMD_NEW_INTERFACE = 5, 7
NL80211_CMD_GET_STATION, NL80211_CMD_NEW_STATION = 17, 19
IFINDEX, IFTYPE, STA_INFO = 3, 5, 21
STA_FLAGS, ASSOC_AT_BOOTTIME = 17, 42
RTM_GETADDR, RTM_NEWADDR, IFA_CACHEINFO = 22, 20, 6
WINDOW = 60


def attribute(data, key):
    found = None
    while data:
        length, kind = struct.unpack_from('=HH', data)
        aligned = (length + 3) & ~3
        if length < 4 or aligned > len(data):
            raise ValueError('invalid netlink attribute length')
        if kind & 0x3fff == key:
            if found is not None:
                raise ValueError('ambiguous netlink attribute')
            found = data[4:length]
        data = data[aligned:]
    if found is None:
        raise ValueError('required netlink attribute unavailable')
    return found


def replies(protocol, request, response, payload, *, dump=False):
    # Private socket, one request to the local kernel. Never subscribe.
    with socket.socket(socket.AF_NETLINK, socket.SOCK_RAW, protocol) as sock:
        sock.settimeout(2)
        sock.bind((0, 0))
        flags = 0x301 if dump else 1  # NLM_F_REQUEST [| NLM_F_DUMP]
        sock.sendto(struct.pack('=IHHII', 16 + len(payload), request, flags, 1, 0) + payload, (0, 0))
        for _ in range(16):
            data, _, flags, peer = sock.recvmsg(65536)
            if peer[0] != 0 or flags & socket.MSG_TRUNC:
                raise ValueError('unexpected or truncated netlink reply')
            while data:
                size, kind, flags, seq, port = struct.unpack_from('=IHHII', data)
                if not 16 <= size <= len(data) or seq != 1 or port != sock.getsockname()[0] or flags & 0x10:
                    raise ValueError('unmatched or interrupted netlink response')
                body, data = data[16:size], data[(size + 3) & ~3:]
                if kind == 3 and dump:  # NLMSG_DONE
                    if data or (body and struct.unpack_from('=i', body)[0]):
                        raise ValueError('incomplete netlink dump')
                    return
                if kind != response:
                    raise ValueError('kernel query failed or not supported')
                yield body
                if not dump:
                    if data or flags & 2:
                        raise ValueError('unexpected multipart reply')
                    return
    raise ValueError('netlink response limit exceeded')


def wireless_family():
    # CTRL_CMD_GETFAMILY, CTRL_ATTR_FAMILY_NAME. The kernel assigns the family ID.
    query = struct.pack('=BBHHH', 3, 1, 0, 12, 2) + b'nl80211\0'
    reply, = replies(NETLINK_GENERIC, GENL_ID_CTRL, GENL_ID_CTRL, query)
    if reply[0] != 1 or attribute(reply[4:], 2) != b'nl80211\0':
        raise ValueError('unexpected generic netlink family')
    return struct.unpack('=H', attribute(reply[4:], 1))[0]


def wireless(family, index, request, response, *, dump=False):
    query = struct.pack('=BBHHHI', request, 1, 0, 8, IFINDEX, index)
    results = list(replies(NETLINK_GENERIC, family, family, query, dump=dump))
    if dump and not results:
        return None
    if len(results) != 1:
        raise ValueError('ambiguous wireless response')
    reply = results[0]
    if reply[0] != response or attribute(reply[4:], IFINDEX) != struct.pack('=I', index):
        raise ValueError('unexpected wireless interface')
    return reply[4:]


def station(index):
    family = wireless_family()
    iface = wireless(family, index, NL80211_CMD_GET_INTERFACE, NL80211_CMD_NEW_INTERFACE)
    if struct.unpack('=I', attribute(iface, IFTYPE))[0] != 2:  # NL80211_IFTYPE_STATION
        raise ValueError('expected a managed station')
    peer = wireless(family, index, NL80211_CMD_GET_STATION, NL80211_CMD_NEW_STATION, dump=True)
    if peer is None:
        return None
    info = attribute(peer, STA_INFO)
    mask, flags = struct.unpack('=II', attribute(info, STA_FLAGS))
    required = (1 << 7) | (1 << 1)  # ASSOCIATED and AUTHORIZED now, not at a known historical time
    if mask & flags & required != required:
        return None
    return struct.unpack('=Q', attribute(info, ASSOC_AT_BOOTTIME))[0]


def ipv4(index):
    query = struct.pack('=BBBBI', socket.AF_INET, 0, 0, 0, 0)
    markers = []
    for reply in replies(NETLINK_ROUTE, RTM_GETADDR, RTM_NEWADDR, query, dump=True):
        family, _, _, scope, netdev = struct.unpack_from('=BBBBI', reply)
        if family != socket.AF_INET or scope != 0 or netdev != index:
            continue
        _, valid, created, updated = struct.unpack('=IIII', attribute(reply[8:], IFA_CACHEINFO))
        if valid:
            markers.append((created, updated))
    if not markers:
        return None, None
    if len(markers) != 1:
        raise ValueError('ambiguous global-scope IPv4 addresses on the built-in station')
    return markers[0]


def nm_last_scan(index):
    # Do not use "nmcli device wifi list": it can request a fresh scan.
    # Allow only a device object and one signed BOOTTIME value out of busctl.
    nm = 'org.freedesktop.NetworkManager'

    def query(*args):
        result = subprocess.run(['busctl', '--system', '--auto-start=no', '--timeout=1', *args],
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                check=True, timeout=1.5)
        return result.stdout.strip()

    try:
        path = query('call', nm, '/org/freedesktop/NetworkManager', nm,
                     'GetDeviceByIpIface', 's', socket.if_indextoname(index))
        match = re.fullmatch(rb'o "(/org/freedesktop/NetworkManager/Devices/[0-9]+)"', path)
        if match:
            value = query('get-property', nm, match[1].decode('ascii'), nm + '.Device.Wireless', 'LastScan')
            if re.fullmatch(rb'x (?:-1|[0-9]{1,19})', value):
                return int(value[2:])
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def identify():
    if ('1c08000.pcie' not in WLAN.resolve(strict=True).parts
            or (WLAN / 'driver').resolve(strict=True).name != 'ath12k_wifi7_pci'
            or [(WLAN / k).read_text().strip() for k in ('vendor', 'device')] != ['0x17cb', '0x1107']):
        raise ValueError('unexpected WLAN controller')
    dev, = (WLAN / 'net').iterdir()
    return int((dev / 'ifindex').read_text()), int((dev / 'carrier_changes').read_text())


def check_time(after, stamp, last_sample):
    _, awake, slept = battery['elapsed'](after, stamp)
    if awake < WINDOW or stamp['mono_s'] < last_sample or abs(slept) > 0.01:
        raise ValueError('wait for the +60s sample or use the most recent cycle')


def same_cycle(after, last_sample):
    if (Path('/proc/sys/kernel/random/boot_id').read_text().strip() != after['boot_id']
            or os.uname().release != after['kernel']
            or os.path.realpath('/run/current-system') != after['current']
            or os.path.realpath('/run/booted-system') != after['booted']
            or any((Path('/sys/power/suspend_stats') / k).read_text().strip() != after['counters'][k]
                   for k in ('success', 'fail'))):
        raise ValueError('boot, system or suspend counters have changed')
    now = battery['clock']()
    check_time(after, now, last_sample)
    return now


def collect(after, last_sample, digest):
    start = same_cycle(after, last_sample)
    index, changes = identify()
    # ath12k's station dump may ask firmware for RSSI. Only one dump,
    # after the battery window closes; never run as a sleep or wake hook.
    assoc = station(index)
    created, updated = ipv4(index)
    scan = nm_last_scan(index)
    if identify() != (index, changes):
        raise ValueError('wireless interface or carrier changed during query')
    end = same_cycle(after, last_sample)
    return {'cycle_sha256': digest, 'begin': start, 'end': end,
            'assoc_boot_ns': assoc, 'ipv4_created_cs': created, 'ipv4_updated_cs': updated,
            'nm_last_scan_boot_ms': scan}


def correlate(after, exit_us, last_sample, digest, markers):
    # The journal stamps the PM exit in MONOTONIC, whereas mac80211 uses
    # BOOTTIME. Use the post-resume clock offset, not wall time or uptime.
    if markers['cycle_sha256'] != digest:
        raise ValueError('markers belong to a different receipt')
    for stamp in (markers['begin'], markers['end']):
        if any(type(stamp[k]) not in (int, float) or not math.isfinite(stamp[k]) for k in ('mono_s', 'boot_s')):
            raise ValueError('invalid observation clock')
        check_time(after, stamp, last_sample)
    end = markers['end']
    duration, awake, gap = battery['elapsed'](markers['begin'], end)
    if max(duration, awake) > 5 or abs(gap) > 0.01:
        raise ValueError('slow or interrupted query')
    exit_mono = exit_us / 1e6
    offset = after['boot_s'] - after['mono_s']
    assoc, created, updated = (markers[k] for k in ('assoc_boot_ns', 'ipv4_created_cs', 'ipv4_updated_cs'))
    flags = []
    radio = ip = None
    if assoc is None:
        flags.append('no_current_authorized_station')
    elif type(assoc) is not int or not 0 < assoc <= end['boot_s'] * 1e9:
        raise ValueError('invalid association timestamp')
    else:
        delta = assoc / 1e9 - (exit_mono + offset)
        if 0 <= delta <= WINDOW:
            radio = delta
        else:
            flags.append('latest_association_outside_first_minute')
    # Linux exports (jiffies - INITIAL_JIFFIES) * 100 / HZ, not BOOTTIME.
    # tstamp may reflect a later lease renewal. Never use it as cstamp.
    if created is None and updated is None:
        flags.append('no_current_ipv4')
    elif (not all(type(v) is int for v in (created, updated)) or not 0 < created <= updated < 2**32
          or updated / 100 > end['mono_s'] + 1 or end['mono_s'] * 100 >= 2**32):
        raise ValueError('invalid or wrapped IPv4 timestamps')
    else:
        delta = created / 100 - exit_mono
        if 0 <= delta <= WINDOW:
            ip = delta
        else:
            flags.append('ipv4_creation_outside_first_minute')
    if radio is not None and ip is not None and ip < radio:
        flags.append('ipv4_predates_latest_association_or_clock_skew')
    report = {'association_after_exit_s': round(radio, 6) if radio is not None else None,
              'ipv4_creation_after_exit_approx_s': round(ip, 3) if ip is not None else None,
              'ipv4_after_association_approx_s': round(ip - radio, 3) if not flags else None,
              'observed_after_exit_s': round(end['mono_s'] - exit_mono, 3), 'flags': flags}
    # LastScan can be overwritten long after recovery. Do not let its absence
    # invalidate an independent association/address pair or invent a duration.
    if 'nm_last_scan_boot_ms' in markers:
        scan = markers['nm_last_scan_boot_ms']
        report.update(nm_last_scan_after_exit_s=None, association_after_nm_last_scan_s=None)
        if scan is None or (type(scan) is int and scan == -1):
            flags.append('no_nm_last_scan')
        elif type(scan) is not int or not 0 < scan <= end['boot_s'] * 1000:
            raise ValueError('invalid LastScan timestamp')
        elif not 0 <= (delta := scan / 1000 - (exit_mono + offset)) <= WINDOW:
            flags.append('nm_last_scan_outside_first_minute')
        else:
            report['nm_last_scan_after_exit_s'] = round(delta, 3)
            if radio is not None:
                if radio < delta:
                    flags.append('nm_last_scan_after_association')
                else:
                    report['association_after_nm_last_scan_s'] = round(radio - delta, 3)
    return report


def cycle_data(path):
    raw = path.read_bytes()
    rows = [json.loads(line) for line in raw.splitlines()]
    battery['replay'](rows)
    # The first Gen 52 recorder ended at +30s. New paired receipts must
    # include the completed +60s follow-up before we query the radio.
    if rows[-1]['kind'] != ('resume-plus-60s' if rows[0]['kind'] == 'settling' else 'resume-plus-30s'):
        raise ValueError('incomplete battery cycle')
    entry, exit_event = [r for r in rows if 'kind' not in r]
    after, = [r for r in rows if r.get('kind') == 'first-resume']
    return after, entry, exit_event, rows[-1]['mono_s'], hashlib.sha256(raw).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cycle', type=Path, help='completed denali-battery-cycle JSONL')
    parser.add_argument('--replay', type=Path, help='prior result JSON instead of querying this boot')
    args = parser.parse_args()
    try:
        after, _, exit_event, last_sample, digest = cycle_data(args.cycle)
        exit_us = int(exit_event['__MONOTONIC_TIMESTAMP'])
        if args.replay:
            markers = json.loads(args.replay.read_text())['markers']
        else:
            markers = collect(after, last_sample, digest)
        report = correlate(after, exit_us, last_sample, digest, markers)
        if not args.replay:
            report['markers'] = markers
        print(json.dumps(report, indent=2, allow_nan=False))
    except (OSError, ValueError, IndexError, KeyError, TypeError, AttributeError, OverflowError, struct.error):
        parser.exit(2, 'Wi-Fi markers unavailable: check completed cycle, boot, clocks and station.\n')


if __name__ == '__main__':
    main()
