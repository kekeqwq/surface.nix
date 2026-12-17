"""Bounded, read-only journal helpers for completed Denali cycles."""

import hashlib
import json
import re
import runpy
import subprocess
from datetime import datetime
from pathlib import Path
from uuid import UUID

battery = runpy.run_path(str(Path(__file__).with_name('denali-battery-cycle.py')))
LIMIT = 4096
US = 1_000_000


def selection(cycle, archived):
    if cycle:
        raw = cycle.read_bytes()
        rows = [json.loads(line) for line in raw.splitlines()]
        battery['replay'](rows)
        if rows[-1]['kind'] != ('resume-plus-60s' if rows[0]['kind'] == 'settling' else 'resume-plus-30s'):
            raise ValueError('incomplete cycle')
        edges = [r for r in rows if 'kind' not in r]
        return UUID(edges[0]['_BOOT_ID']).hex, edges, hashlib.sha256(raw).hexdigest()
    boot, stamp = archived
    when = datetime.fromisoformat(stamp)
    if when.utcoffset() is None or when.microsecond:
        raise ValueError('specify the whole PM exit second with an explicit offset')
    return UUID(boot).hex, int(when.timestamp()), None


def kernel(row):
    # Only LOG_KERN, not userspace messages sent to /dev/kmsg.
    return row.get('_TRANSPORT') == 'kernel' and row.get('SYSLOG_FACILITY') == '0'


def printk_stamp(row):
    # journald-kmsg.c in systemd 262.2 writes both names from the same
    # /dev/kmsg field. On rc4 that field is printk's local_clock(), NOT
    # either journal receipt time or the nl80211 BOOTTIME time base.
    first = row.get('_SOURCE_MONOTONIC_TIMESTAMP')
    if (isinstance(first, str) and first == row.get('_SOURCE_BOOTTIME_TIMESTAMP')
            and re.fullmatch('[1-9][0-9]{0,19}', first)):
        return int(first)
    return None


def query(boot, pattern, fields, sources):
    fields = (*battery['JOURNAL_FIELDS'], '_TRANSPORT', 'SYSLOG_FACILITY', *fields)
    cmd = ['journalctl', '--boot=' + boot, '--reverse', '--quiet', '--no-pager', '--output=json',
           '--output-fields=' + ','.join(fields), '--case-sensitive=yes', '--grep=' + pattern,
           '--lines=' + str(LIMIT + 1), *sources]
    data = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          check=True, timeout=20).stdout.splitlines()
    if len(data) > LIMIT:
        raise ValueError('possibly truncated journal')
    return (json.loads(line) for line in reversed(data))


def edge_digest(edges):
    anchor = json.dumps(edges, sort_keys=True, separators=(',', ':')).encode()
    return hashlib.sha256(anchor).hexdigest()


def window(rows, boot, target, *, lead_s, tail_s):
    # Realtime is only a selector for archived PM exits, never a duration.
    edges, originals, events = [], [], []
    previous = -1
    for row in rows:
        stamp = row['__MONOTONIC_TIMESTAMP']
        if row['_BOOT_ID'] != boot or not re.fullmatch('[0-9]{1,20}', stamp) or int(stamp) < previous:
            raise ValueError('mixed or unordered journal')
        previous = int(stamp)
        if (kernel(row) and isinstance(row['MESSAGE'], str)
                and re.match('PM: suspend (?:entry|exit)', row['MESSAGE'])):
            if not re.fullmatch('[0-9]{1,20}', row['__REALTIME_TIMESTAMP']):
                raise ValueError('invalid realtime')
            edges.append({k: row[k] for k in battery['JOURNAL_FIELDS']})
            originals.append(row)
        events.append((previous, row))
    if isinstance(target, list):
        matches = [i for i, edge in enumerate(edges) if edge == target[1]]
    else:
        matches = [i for i, edge in enumerate(edges) if edge['MESSAGE'] == battery['EXIT']
                   and int(edge['__REALTIME_TIMESTAMP']) // US == target]
    if len(matches) != 1 or matches[0] == 0:
        raise ValueError('unavailable or ambiguous exit')
    i = matches[0]
    entry, leave = edges[i-1:i+1]
    if (entry['MESSAGE'] != battery['ENTRY'] or leave['MESSAGE'] != battery['EXIT']
            or (isinstance(target, list) and [entry, leave] != target)):
        raise ValueError('wrong entry or exit')
    start, end = (int(edge['__MONOTONIC_TIMESTAMP']) for edge in (entry, leave))
    # Split short intervening awake windows at their midpoint. Do not use a
    # tie, or combine two adjacent cycles to infer a complete sequence.
    lower, upper = max(0, start - lead_s * US), end + tail_s * US
    if i > 1:
        lower = max(lower, (start + int(edges[i-2]['__MONOTONIC_TIMESTAMP'])) // 2 + 1)
    if i + 1 < len(edges):
        upper = min(upper, (end + int(edges[i+1]['__MONOTONIC_TIMESTAMP']) - 1) // 2)
    if not lower <= start < end <= upper:
        raise ValueError('overlapping PM edges')
    selected = [(stamp - end, row) for stamp, row in events if lower <= stamp <= upper]
    info = {'pm_edges_sha256': edge_digest([entry, leave]), 'pm_entry_us_from_pm_exit': start - end,
            'window_us_from_pm_exit': [lower - end, upper - end]}
    return originals[i-1:i+1], selected, info
