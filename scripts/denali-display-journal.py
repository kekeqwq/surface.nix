"""Read existing Niri/lid messages around one completed deep sleep, without a display connection.

Emit only relative journal times and fixed labels. No follow, logging changes,
Wayland calls, pixels, EDID, credentials or assertion of a visible frame.
"""

import argparse
import json
import re
import runpy
import subprocess
from pathlib import Path

journal = runpy.run_path(str(Path(__file__).with_name('denali-journal-window.py')))
LIMIT = journal['LIMIT']
selection = journal['selection']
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
    _, selected, info = journal['window'](rows, boot, target, lead_s=60, tail_s=90)
    seen, result = set(), []
    for offset, row in selected:
        if label := classify(row):
            if not label.startswith('logind_'):
                if not all(re.fullmatch('[1-9][0-9]*', row[k]) for k in ('_UID', '_PID')):
                    raise ValueError('invalid Niri identity')
                seen.add((row['_UID'], row['_PID'], row['_EXE'], row.get('_SYSTEMD_INVOCATION_ID')))
            result.append([offset, label])
    if len(seen) != 1:
        raise ValueError('missing or multiple Niri instances')
    return {**info, 'events_us_from_pm_exit': result}


def collect(boot):
    return journal['query'](boot, FILTER, ('_SYSTEMD_UNIT', '_SYSTEMD_USER_UNIT', '_SYSTEMD_INVOCATION_ID',
                                           '_COMM', '_UID', '_PID', '_EXE'),
                            ('_TRANSPORT=kernel', '+', '_SYSTEMD_UNIT=systemd-logind.service',
                             '+', '_SYSTEMD_USER_UNIT=niri.service', '_COMM=niri'))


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
