"""Read existing Niri/lid messages around one completed deep sleep, without a display connection.

Emit only relative journal times and fixed labels. No follow, logging changes,
Wayland calls, pixels, EDID, credentials or assertion of a visible frame.
"""

import argparse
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
NIRI = {
    'INFO niri::niri: locking session': 'lock_request',
    'INFO niri::niri: locking session (replacing existing dead lock)': 'lock_replacement',
    'INFO niri::niri: unlocking session': 'unlock',
    'DEBUG niri::niri: laptop lid closed': 'niri_lid_closed',
    'DEBUG niri::niri: laptop lid opened': 'niri_lid_opened',
}
for connector, name in (('eDP-1', 'edp'), ('DP-1', 'dp1'), ('DP-2', 'dp2')):
    NIRI[f'DEBUG niri::backend::tty: disconnecting connector: "{connector}"'] = name + '_disconnecting'
    NIRI[f'DEBUG niri::backend::tty: connecting connector: {connector}'] = name + '_connecting'
    NIRI[f'DEBUG niri::niri: putting output {connector}'] = name + '_placed'
LOGIND = {'Lid opened.': 'logind_lid_opened', 'Lid closed.': 'logind_lid_closed'}
FILTER = (r'^(?:PM: suspend (?:entry|exit)|Lid (?:opened|closed)\.$)|'
          r'(?:locking session|laptop lid |(?:dis)?connecting connector: |putting output (?:eDP-1|DP-[12]) at )')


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


def classify(row):
    msg = row['MESSAGE']
    # systemd 262 logs-show.c emits byte arrays for non-printable fields,
    # including the SGR escapes in tracing-subscriber output. Do not join
    # repeated MESSAGE fields, replace invalid bytes, or parse multiline text.
    if isinstance(msg, list):
        if len(msg) > 1024 or any(type(b) is not int or not 0 <= b < 128 for b in msg):
            return None
        msg = bytes(msg).decode('ascii')
    if not isinstance(msg, str) or len(msg) > 1024 or '\n' in msg or '\r' in msg:
        return None
    if (row.get('_SYSTEMD_UNIT') == 'systemd-logind.service' and row.get('_COMM') == 'systemd-logind'
            and row.get('_TRANSPORT') == 'journal'):
        return LOGIND.get(msg)
    if (row.get('_SYSTEMD_USER_UNIT') != 'niri.service' or row.get('_COMM') != 'niri'
            or row.get('_TRANSPORT') != 'stdout'
            or not re.fullmatch(r'/nix/store/[0-9a-z]{32}-niri-26\.04/bin/niri', row.get('_EXE', ''))):
        return None
    # tracing-subscriber's compact formatter. Do not search an arbitrary log
    # payload for a substring that could also occur in a title or client error.
    msg = re.sub(r'\x1b\[[0-9;]*m', '', msg)
    msg = re.sub(r'^(?:[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+Z )? *', '', msg)
    if 'putting output ' in msg:
        placement = re.fullmatch(r'(.+) at x=-?[0-9]+ y=-?[0-9]+', msg)
        return NIRI.get(placement[1]) if placement else None
    return NIRI.get(msg)


def project(rows, boot, target):
    # Use realtime only to select a legacy PM exit. All comparisons and
    # offsets below use the journal's MONOTONIC clock, which excludes sleep.
    edges, events = [], []
    previous = -1
    for row in rows:
        stamp = row['__MONOTONIC_TIMESTAMP']
        if row['_BOOT_ID'] != boot or not re.fullmatch('[0-9]{1,20}', stamp) or int(stamp) < previous:
            raise ValueError('mixed or unordered journal')
        previous = int(stamp)
        if (row.get('_TRANSPORT') == 'kernel' and row.get('SYSLOG_FACILITY') == '0'
                and isinstance(row['MESSAGE'], str) and re.match('PM: suspend (?:entry|exit)', row['MESSAGE'])):
            if not re.fullmatch('[0-9]{1,20}', row['__REALTIME_TIMESTAMP']):
                raise ValueError('invalid realtime')
            edges.append({k: row[k] for k in battery['JOURNAL_FIELDS']})
        elif label := classify(row):
            events.append((previous, label, row))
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
    # tie, or combine two adjacent cycles to infer a complete lid sequence.
    lower, upper = max(0, start - 60 * US), end + 90 * US
    if i > 1:
        lower = max(lower, (start + int(edges[i-2]['__MONOTONIC_TIMESTAMP'])) // 2 + 1)
    if i + 1 < len(edges):
        upper = min(upper, (end + int(edges[i+1]['__MONOTONIC_TIMESTAMP']) - 1) // 2)
    if not lower <= start < end <= upper:
        raise ValueError('overlapping PM edges')
    seen, result = set(), []
    for stamp, label, row in events:
        if lower <= stamp <= upper:
            if not label.startswith('logind_'):
                if not all(re.fullmatch('[1-9][0-9]*', row[k]) for k in ('_UID', '_PID')):
                    raise ValueError('invalid Niri identity')
                seen.add((row['_UID'], row['_PID'], row['_EXE'], row.get('_SYSTEMD_INVOCATION_ID')))
            result.append([stamp - end, label])
    if len(seen) != 1:
        raise ValueError('missing or multiple Niri instances')
    anchor = json.dumps([entry, leave], sort_keys=True, separators=(',', ':')).encode()
    return {'pm_edges_sha256': hashlib.sha256(anchor).hexdigest(), 'pm_entry_us_from_pm_exit': start - end,
            'window_us_from_pm_exit': [lower - end, upper - end], 'events_us_from_pm_exit': result}


def collect(boot):
    fields = (*battery['JOURNAL_FIELDS'], '_TRANSPORT', 'SYSLOG_FACILITY', '_SYSTEMD_UNIT', '_SYSTEMD_USER_UNIT',
              '_SYSTEMD_INVOCATION_ID', '_COMM', '_UID', '_PID', '_EXE')
    cmd = ['journalctl', '--boot=' + boot, '--reverse', '--quiet', '--no-pager', '--output=json',
           '--output-fields=' + ','.join(fields), '--case-sensitive=yes', '--grep=' + FILTER, '--lines=' + str(LIMIT + 1),
           '_TRANSPORT=kernel', '+', '_SYSTEMD_UNIT=systemd-logind.service', '+', '_SYSTEMD_USER_UNIT=niri.service',
           '_COMM=niri']
    data = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          check=True, timeout=20).stdout.splitlines()
    if len(data) > LIMIT:
        raise ValueError('possibly truncated journal')
    return (json.loads(line) for line in reversed(data))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--cycle', type=Path, help='completed battery JSONL; match both PM edges exactly')
    mode.add_argument('--archived', nargs=2, metavar=('BOOT_ID', 'EXIT_SECOND'),
                      help='legacy receipt only: full boot UUID and PM exit ISO second with timezone')
    args = parser.parse_args()
    try:
        boot, target, digest = selection(args.cycle, args.archived)
        result = project(collect(boot), boot, target)
        print(json.dumps({'cycle_sha256': digest, **result}, indent=2))
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, OverflowError, subprocess.SubprocessError):
        parser.exit(2, 'Display timeline unavailable: verify PM edges, journal access and one Niri session.\n')


if __name__ == '__main__':
    main()
