"""Review a Gen 55 boot or observe one attended, manually initiated bare night.

Default: read-only review, including charge-limit *cache*, not firmware policy.
No service installation, suspend request, scheduled wake, radio query or writes
to hardware. Only the owner runs --observe, once, at the local terminal.
"""

import argparse
import hashlib
import json
import os
import re
import runpy
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
battery = runpy.run_path(str(HERE / 'denali-battery-cycle.py'))
gen55 = runpy.run_path(str(HERE / 'denali-gen55-check.py'))
SOURCES = (Path(__file__).name, 'denali-gen55-check.py', 'denali-battery-cycle.py', 'denali-suspend-readout.py')
IDENTITY = battery['REVIEW_KEYS']
RELEASE = '7.4.0-rc4-Surface'
POSTURES = ('open', 'folded', 'detached')
HISTORY = '2026-12-17: initial cache 0/0, last request 95/100 enable=1; no verified disable or firmware readback'


def charge_cache():
    folder = gen55['SUPPLY'] / 'qcom-battmgr-bat'
    values = [gen55['read'](folder / f'charge_control_{k}_threshold') for k in ('start', 'end')]
    if not all(re.fullmatch(r'(?:[0-9]|[1-9][0-9]|100)', v) for v in values):
        raise ValueError('charge threshold cache unavailable; do not change it')
    return list(map(int, values))


def review_code(review):
    # Consistency check only, not authentication. Exclude meter levels, wall
    # time and other naturally varying measurements from this comparison.
    payload = json.dumps(review, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
    return hashlib.sha256(payload).hexdigest()[:12]


def review():
    facts = gen55['snapshot']()
    errors, notes = gen55['check'](facts)
    if errors or facts['release'] != RELEASE:
        raise ValueError('Gen 55 not verified; run denali-gen55-check.py')
    profile = gen55['GEN55']
    if os.readlink(profile.with_name('system')) != profile.name:
        raise ValueError('selected system profile is not Gen 55')
    row = battery['snapshot']('check')
    if (row['current'] != row['booted'] or row['current'] != str(profile.resolve(strict=True))
            or Path(row['current']).name != facts['gen55'] or row['kernel'] != RELEASE or not row['boot_id']
            or not all((row['counters'][k] or '').isdigit() for k in ('success', 'fail'))):
        raise ValueError('boot, system or suspend counters unavailable or inconsistent')
    data = {'generation': 55, 'baseline': {k: row[k] for k in IDENTITY},
            'scripts_sha256': {name: hashlib.sha256((HERE / name).read_bytes()).hexdigest() for name in SOURCES},
            'charge_threshold_cache_pct': charge_cache(), 'charge_history': HISTORY}
    return data, row, notes


def describe(data, row, notes):
    gauges = {name: {k: row['power'][name][k] for k in ('status', 'capacity', 'energy_now', 'energy_full')}
              for name in battery['GAUGES']}
    # Review is allowed on AC. These are NOT the two required unplugged samples.
    return {'review_code': review_code(data), 'generation': data['generation'], 'kernel': row['kernel'],
            'counters': row['counters'], 'notes': notes, 'charge_history': data['charge_history'],
            'charge_threshold_cache_pct': data['charge_threshold_cache_pct'], 'gauges': gauges,
            'online': {k: row['power'][k]['online'] for k in battery['INPUTS']},
            'bare_preflight_errors_now': battery['preflight'](row)}


def observe(posture, directory=Path('/var/log')):
    if not sys.stdin.isatty() or not sys.stdout.isatty() or os.environ.get('SSH_CONNECTION'):
        raise ValueError('attended terminal required')
    print('Save work. Disconnect both ports and magnetic power. Keep the keyboard position fixed.')
    code = input('Enter the previously reviewed Gen 55 code to start checks, or Ctrl-C to cancel: ').strip()
    if not re.fullmatch('[0-9a-f]{12}', code):
        raise ValueError('no reviewed baseline')
    data, row, _ = review()
    if code != review_code(data):
        raise ValueError('boot, counters, policy, charge cache or scripts changed; review again')
    if errors := battery['preflight'](row):
        raise ValueError(', '.join(errors))
    fd, path = tempfile.mkstemp(prefix='denali-bare-gen55.', suffix='.jsonl', dir=directory)
    with os.fdopen(fd, 'w') as out:
        print(f'Private receipt: {path}', flush=True)
        battery['observe'](out, review={**data, 'review_code': code, 'keyboard_reported': posture})
    return replay(Path(path))


def replay(path):
    rows = [json.loads(line) for line in path.read_bytes().splitlines()]
    report = battery['replay'](rows)
    if (rows[0].get('kind') != 'settling' or rows[-1].get('kind') != 'resume-plus-60s'
            or 'requested_topology' in report):
        raise ValueError('need a complete bare night receipt')
    if not rows[0].get('review') or battery['stability'](*rows[:2]):
        raise ValueError('missing night review or invalid preflight')
    data = rows[0]['review'].copy()
    posture = data.pop('keyboard_reported')
    code = data.pop('review_code')
    cache = data['charge_threshold_cache_pct']
    if (posture not in POSTURES or data['generation'] != 55 or data['charge_history'] != HISTORY
            or rows[0]['kernel'] != RELEASE or code != review_code(data)
            or data['baseline'] != {k: rows[0][k] for k in IDENTITY}
            or not isinstance(cache, list) or len(cache) != 2 or not all(type(v) is int and 0 <= v <= 100 for v in cache)
            or set(data['scripts_sha256']) != set(SOURCES)
            or not all(re.fullmatch('[0-9a-f]{64}', v) for v in data['scripts_sha256'].values())):
        raise ValueError('inconsistent night review')
    return {**report, 'keyboard_reported': posture, 'charge_history': HISTORY,
            'charge_threshold_cache_pct': cache, 'review_code': code}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--observe', choices=POSTURES, metavar='KEYBOARD',
                      help='owner only: open, folded or detached; never initiates sleep')
    mode.add_argument('--replay', type=Path, help='offline, including provenance checks')
    args = parser.parse_args(argv)
    try:
        if args.replay:
            result = replay(args.replay)
        elif os.geteuid() != 0:
            raise ValueError('need root to read debugfs')
        elif args.observe:
            result = observe(args.observe)
        else:
            result = describe(*review())
        print(json.dumps(result, indent=2, allow_nan=False))
    except (KeyboardInterrupt, EOFError):
        parser.exit(2, 'Cancelled. Do not press the power key.\n')
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, subprocess.SubprocessError) as exc:
        parser.exit(2, f'Gen 55 night unavailable: {exc}\n')


if __name__ == '__main__':
    main()
