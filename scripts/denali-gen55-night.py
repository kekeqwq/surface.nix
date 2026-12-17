"""Review a Gen 55 boot or observe one attended, manually initiated night.

Bare by default. --dp2-only is a separate observation, never a bare comparison.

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
BAT1_CACHE_MS = '1000'  # rc4 surface_battery default; never change it for a test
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


def source_hashes():
    return {name: hashlib.sha256((HERE / name).read_bytes()).hexdigest() for name in SOURCES}


def review(*, dp2_only=False):
    facts = gen55['snapshot']()
    errors, notes = gen55['check'](facts)
    if errors or facts['release'] != RELEASE:
        raise ValueError('Gen 55 not verified; run denali-gen55-check.py')
    profile = gen55['GEN55']
    if os.readlink(profile.with_name('system')) != profile.name:
        raise ValueError('selected system profile is not Gen 55')
    row = battery['snapshot']('check', dp2_only=dp2_only)
    if (row['current'] != row['booted'] or row['current'] != str(profile.resolve(strict=True))
            or Path(row['current']).name != facts['gen55'] or row['kernel'] != RELEASE or not row['boot_id']
            or not all((row['counters'][k] or '').isdigit() for k in ('success', 'fail'))):
        raise ValueError('boot, system or suspend counters unavailable or inconsistent')
    if row['policy'].get('bat1_cache_ms') != BAT1_CACHE_MS:
        raise ValueError('missing or unexpected BAT1 cache time')
    if not battery['known_pcie_wake'](row['policy']):
        raise ValueError('PCIe wake permissions unavailable; check both ports and endpoints')
    if not battery['known_usb_pm'](row):
        raise ValueError('USB power policy or lid wake unavailable; check both controllers, xHCI, root hubs and gpio-keys')
    if not battery['known_dp_control'](row['policy']):
        raise ValueError('external DP runtime policy unavailable; check both msm-dp-display controllers')
    data = {'generation': 55, 'baseline': battery['review_baseline'](row, dp2_only=dp2_only),
            'scripts_sha256': source_hashes(),
            'charge_threshold_cache_pct': charge_cache(), 'charge_history': HISTORY}
    return data, row, notes


def describe(data, row, notes):
    gauges = {name: {k: row['power'][name][k] for k in ('status', 'capacity', 'energy_now', 'energy_full')}
              for name in battery['GAUGES']}
    # Review is allowed on AC. These are NOT the two required unplugged samples.
    if data['baseline'].get('requested_topology') == 'dp2-only':
        checks = {'requested_topology': 'dp2-only', 'port1_orientation': row['typec']['port1'],
                  'dp2_only_preflight_errors_now': battery['preflight'](row, dp2_only=True)}
    else:
        checks = {'bare_preflight_errors_now': battery['preflight'](row)}
    return {'review_code': review_code(data), 'generation': data['generation'], 'kernel': row['kernel'],
            'counters': row['counters'], 'notes': notes, 'charge_history': data['charge_history'],
            'bat1_cache_ms': int(row['policy']['bat1_cache_ms']), 'pcie_wake': row['policy']['pcie_wake'],
            'usb_pm': row['policy']['usb_pm'], 'pre_suspend_wake': row['policy']['wake'],
            'usb_runtime_status': row.get('usb_runtime_status'), 'dp_control': row['policy']['dp_control'],
            'dp_runtime_status': {addr: battery['dp_sample'](row, addr).get('status') for addr in battery['DP_HOSTS']},
            'charge_threshold_cache_pct': data['charge_threshold_cache_pct'], 'gauges': gauges,
            'online': {k: row['power'][k]['online'] for k in battery['INPUTS']},
            **checks}


def observe(posture, directory=Path('/var/log'), *, dp2_only=False):
    if not sys.stdin.isatty() or not sys.stdout.isatty() or os.environ.get('SSH_CONNECTION'):
        raise ValueError('attended terminal required')
    if dp2_only:
        if posture != 'open':
            raise ValueError('DP-2 observation starts with the keyboard open')
        print('DP-2 only, NOT bare. Save work. Keep upper display only. No USB devices or external power.')
        print('Start with lid open. Record the lid actions separately from both power-key presses.')
    else:
        print('Save work. Disconnect both ports and magnetic power. Keep the keyboard position fixed.')
    code = input('Enter the previously reviewed Gen 55 code to start checks, or Ctrl-C to cancel: ').strip()
    if not re.fullmatch('[0-9a-f]{12}', code):
        raise ValueError('no reviewed baseline')
    data, row, _ = review(dp2_only=dp2_only)
    if code != review_code(data):
        raise ValueError('profile, route, boot, counters, policy, charge cache or scripts changed; review again')
    if errors := battery['preflight'](row, dp2_only=dp2_only):
        raise ValueError(', '.join(errors))
    prefix = 'denali-dp2-gen55.' if dp2_only else 'denali-bare-gen55.'
    fd, path = tempfile.mkstemp(prefix=prefix, suffix='.jsonl', dir=directory)
    with os.fdopen(fd, 'w') as out:
        print(f'Private receipt: {path}', flush=True)
        battery['observe'](out, dp2_only=dp2_only, review={**data, 'review_code': code, 'keyboard_reported': posture})
    return replay(Path(path), dp2_only=dp2_only)


def replay(path, *, dp2_only=False):
    return replay_rows([json.loads(line) for line in path.read_bytes().splitlines()], dp2_only=dp2_only)


def dp2_samples(rows):
    # Preserve every generic change flag. A lid edge may affect eDP enablement,
    # but this projection cannot establish a lid edge or continuous attachment.
    start = rows[0]
    panel, = (k for k in start['displays'] if re.fullmatch(r'card\d+-eDP-1', k))
    link = panel.removesuffix('eDP-1') + 'DP-2'
    result = {}
    for row in (*rows[:2], *rows[-3:]):
        enabled = row.get('enabled', {})
        same = (battery['topology'](row, dp2_only=True)
                and all(row.get(k) == start[k] for k in battery['TOPOLOGY_KEYS'] if k != 'enabled')
                and enabled == {**start['enabled'], panel: enabled.get(panel)})
        result[row['kind']] = {'edp_enabled': enabled.get(panel), 'dp2_enabled': enabled.get(link),
                               'same_route_except_edp_enabled': same}
    return result


def replay_rows(rows, *, dp2_only=False):
    report = battery['replay'](rows)
    profile = 'dp2-only' if dp2_only else 'bare'
    if (rows[0].get('kind') != 'settling' or rows[-1].get('kind') != 'resume-plus-60s'
            or report.get('requested_topology', 'bare') != profile):
        raise ValueError(f'need a complete {profile} night receipt')
    if not rows[0].get('review') or battery['stability'](*rows[:2], dp2_only=dp2_only):
        raise ValueError('missing night review or invalid preflight')
    data = rows[0]['review'].copy()
    posture = data.pop('keyboard_reported')
    code = data.pop('review_code')
    cache = data['charge_threshold_cache_pct']
    if (posture not in POSTURES or data['generation'] != 55 or data['charge_history'] != HISTORY
            or rows[0]['kernel'] != RELEASE or code != review_code(data)
            or data['baseline'] != battery['review_baseline'](rows[0], dp2_only=dp2_only)
            or not isinstance(cache, list) or len(cache) != 2 or not all(type(v) is int and 0 <= v <= 100 for v in cache)
            or set(data['scripts_sha256']) != set(SOURCES)
            or not all(re.fullmatch('[0-9a-f]{64}', v) for v in data['scripts_sha256'].values())):
        raise ValueError('inconsistent night review')
    if dp2_only:
        if (posture != 'open' or data['scripts_sha256'] != source_hashes()
                or rows[0]['policy'].get('bat1_cache_ms') != BAT1_CACHE_MS
                or not battery['known_pcie_wake'](rows[0]['policy']) or not battery['known_usb_pm'](rows[0])
                or not battery['known_dp_control'](rows[0]['policy'])):
            raise ValueError('need reviewed DP-2 policy, open keyboard and exact recording scripts')
        report['dp2_samples'] = dp2_samples(rows)
        if 'press_to_entry_s' not in report:
            report['flags'].append('missing_initiating_press')
        elif any(m['mono_s'] + m['read_s'] > int(rows[2]['__MONOTONIC_TIMESTAMP']) / 1e6
                 for m in (rows[1]['power'][name] for name in battery['GAUGES'])):
            report['flags'].append('press_before_meter_reads_completed')
    return {**report, 'keyboard_reported': posture, 'charge_history': HISTORY,
            'charge_threshold_cache_pct': cache, 'review_code': code}


def comparison_input(path):
    raw = path.read_bytes()
    rows = [json.loads(line) for line in raw.splitlines()]
    report = replay_rows(rows)
    start, before = rows[:2]
    first, p30, p60 = rows[-3:]
    # Unpaired secondary counters limit attribution, not the BAT1 reading.
    # All other flags, including an invalid APSS cross-check, need review.
    diagnostic = {'unpaired:' + mode for mode in battery['MODES'] if mode != 'apss'}
    if 'press_to_entry_s' not in report or set(report['flags']) - diagnostic:
        raise ValueError('missing initiating press or flagged cycle; replay separately')
    press = before['mono_s'] + report['before_to_press_s']
    meters = [before['power'][k] for k in battery['GAUGES']]
    if any(m['mono_s'] + m['read_s'] > press for m in meters):
        raise ValueError('press before the meter reads completed')
    a, b = (r['power']['BAT1'] for r in (before, first))
    awake_limit = b['mono_s'] + b['read_s'] - a['mono_s']
    if awake_limit > 30:
        raise ValueError('long awake boundary within BAT1 window; replay separately')
    if start['review']['scripts_sha256'] != source_hashes():
        raise ValueError('compare with the exact four recording scripts')
    # Only DWC3 and gpio-keys are reset by the required suspend oneshot.
    # Do not exempt xHCI or the root hubs. Runtime status is diagnostic only.
    policy = before['policy'].copy()
    wake = policy.pop('wake')
    resumed = {**policy, 'wake': first['policy']['wake']}
    if (policy.get('bat1_cache_ms') != BAT1_CACHE_MS or not battery['known_pcie_wake'](policy)
            or not battery['known_usb_pm'](before) or not battery['known_dp_control'](policy)
            or any(r['policy'] != resumed for r in (first, p30, p60))):
        raise ValueError('unknown wake permissions or changed resume policy')
    common = {'system': start['current'], 'policy': policy, 'keyboard_reported': report['keyboard_reported'],
              'charge_threshold_cache_pct': report['charge_threshold_cache_pct'],
              'topology': {k: before.get(k) for k in battery['TOPOLOGY_KEYS']}}
    if any(battery['separated'](r) for r in (p30, p60)):
        raise ValueError('follow-up meter gap over 2 percent')
    levels = [int(r['power']['BAT1']['energy_now']) for r in (first, p30, p60)]
    if not levels[0] >= levels[1] >= levels[2]:
        raise ValueError('BAT1 rose during follow-up')
    sam = report['gauges']['BAT1']
    sleep = report['os_sleep_s']
    # Charge the whole observed loss, including awake edges, to the budget
    # for actual OS sleep. Never extrapolate a short run or pool two nights.
    margins = {}
    for target in (300, 200):
        budget = sleep * target * 1000 / 3600
        margins[f'{target}mW'] = {'budget_uWh': budget, 'remaining_uWh': budget - sam['drop_uWh']}
    summary = {'cycle_sha256': hashlib.sha256(raw).hexdigest(), 'os_sleep_s': sleep,
               'covers_8h': sleep >= 8 * 3600, 'awake_s': report['awake_s'],
               'BAT1': {**sam, 'before_uWh': int(a['energy_now']), 'first_uWh': levels[0],
                        'full_uWh': int(a['energy_full']), 'read_awake_limit_s': awake_limit,
                        'read_ms': [1000 * m['read_s'] for m in (a, b)],
                        'budget_for_actual_sleep': margins,
                        'extra_drop_since_first_uWh': {'30s': levels[0] - levels[1], '60s': levels[0] - levels[2]}},
               'wake_before': wake, 'usb_runtime_status': report['usb_runtime_status'], 'dp_awake': report['dp_awake'],
               'qcom_diagnostic': report['gauges']['qcom-battmgr-bat'],
               'pmic_minus_sam_uWh': report['pmic_minus_sam_uWh'], 'cycle_flags': report['flags']}
    return common, start, p60, summary


def compare(earlier, later):
    a, _, end, first = comparison_input(earlier)
    b, start, _, second = comparison_input(later)
    if a != b:
        raise ValueError('different system, policy, keyboard, charge cache or topology')
    same_boot = end['boot_id'] == start['boot_id']
    if same_boot:
        # Do not use a filename, a wall-clock date or a digest as a cycle ID.
        # A repeated/reformatted record must fail even if its hash is different.
        final = [end['power'][name] for name in battery['GAUGES']]
        if (any(start[k] <= m[k] + m['read_s'] for k in ('boot_s', 'mono_s') for m in final)
                or any(int(start['counters'][k]) < int(end['counters'][k]) for k in ('success', 'fail'))):
            raise ValueError('duplicate, overlapping or out-of-order cycles')
        _, _, sleep = battery['elapsed'](end, start)
        if int(start['counters']['success']) == int(end['counters']['success']) and abs(sleep) > 0.01:
            raise ValueError('unexplained sleep between cycles')
    return {'generation': 55, 'same_boot': same_boot, 'keyboard_reported': a['keyboard_reported'],
            'charge_history': HISTORY, 'charge_threshold_cache_pct': a['charge_threshold_cache_pct'],
            'bat1_cache_ms': int(a['policy']['bat1_cache_ms']), 'pcie_wake': a['policy']['pcie_wake'],
            'usb_pm': a['policy']['usb_pm'], 'dp_control': a['policy']['dp_control'], 'cycles': [first, second]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dp2-only', action='store_true',
                        help='upper DP-2 observation only: review, --observe open or --replay; never --compare')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--observe', choices=POSTURES, metavar='KEYBOARD',
                      help='owner only: open, folded or detached; never initiates sleep')
    mode.add_argument('--replay', type=Path, help='offline, including provenance checks')
    mode.add_argument('--compare', type=Path, nargs=2, metavar=('EARLIER', 'LATER'),
                      help='offline, two separate bare receipts; report actual-duration budgets, not a verdict')
    args = parser.parse_args(argv)
    if args.compare and args.dp2_only:
        parser.error('--compare accepts bare nights only')
    try:
        if args.compare:
            result = compare(*args.compare)
        elif args.replay:
            result = replay(args.replay, dp2_only=args.dp2_only)
        elif os.geteuid() != 0:
            raise ValueError('need root to read debugfs')
        elif args.observe:
            result = observe(args.observe, dp2_only=args.dp2_only)
        else:
            result = describe(*review(dp2_only=args.dp2_only))
        print(json.dumps(result, indent=2, allow_nan=False))
    except (KeyboardInterrupt, EOFError):
        parser.exit(2, 'Cancelled. Do not press the power key.\n')
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError,
            OverflowError, subprocess.SubprocessError) as exc:
        parser.exit(2, f'Gen 55 night unavailable: {exc}\n')


if __name__ == '__main__':
    main()
