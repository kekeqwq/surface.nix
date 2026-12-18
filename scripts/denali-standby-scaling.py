"""Stress-test a fixed-cost explanation with two completed Denali battery receipts.

Arguments are roles, not time order. This is an offline sensitivity check,
not a matched trial, a sleep-power estimator or Gen 55 qualification.
"""

import argparse
import hashlib
import json
import os
import runpy
import stat
from pathlib import Path

edges = runpy.run_path(str(Path(__file__).with_name('denali-battery-edges.py')))
battery, window = edges['battery'], edges['window']
MODES = window['MODES']
# Allow a long operator delay and coarse diagnostic meter, never a bad
# primary meter, changed topology, unknown wake, or unverified APSS.
DIAGNOSTIC = {'long_awake_boundary', 'unpaired:adsp', 'qcom-battmgr-bat:at_most_one_grid_step',
              'qcom-battmgr-bat:changed_full_plateau_or_no_drop'}


def read_cycle(path):
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError('duplicate field')
        return result

    original = path.stat(follow_symlinks=False)
    if not stat.S_ISREG(original.st_mode) or not 0 < original.st_size <= 256 * 1024:
        raise ValueError('expected a bounded regular receipt')
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as f:
        if not os.path.samestat(original, os.fstat(f.fileno())):
            raise ValueError('receipt replaced')
        raw = f.read(original.st_size + 1)
    lines = raw.decode('utf-8').splitlines()
    if len(raw) != original.st_size or len(lines) not in (7, 8):
        raise ValueError('incomplete or changed receipt')
    rows = [json.loads(line, object_pairs_hook=unique) for line in lines]
    return rows, hashlib.sha256(raw).hexdigest()


def validate_samples(rows):
    before, first = rows[1], rows[4]
    policy = {**before['policy'], 'wake': first['policy']['wake']}
    if any(r['policy'] != policy for r in rows[4:]):
        raise ValueError('changed resume policy')
    for r in (*rows[:2], *rows[4:]):
        if any(r[k] != before[k] for k in ('mem_sleep', 'pm_test')):
            raise ValueError('changed PM selection')
        if battery['separated'](r):
            raise ValueError('diverging meters')
        for name in battery['GAUGES']:
            meter = r['power'][name]
            if any(not isinstance(meter[k], str) or not meter[k].isdecimal()
                   for k in ('capacity', 'energy_now', 'energy_full')):
                raise ValueError('invalid meter reading')
            if meter['energy_full'] != before['power'][name]['energy_full']:
                raise ValueError('changed full reference')
        for mode in battery['MODES']:
            if not battery['valid_counter'](battery['counter_fields'](r, mode)):
                raise ValueError('invalid firmware fields')
        readings = [r['power'][k] for k in battery['GAUGES']] + [r['firmware'][m] for m in battery['MODES']]
        if any(not battery['timely'](r, s) or type(s['read_s']) not in (int, float) for s in readings):
            raise ValueError('mistimed sample')
        for s in (r, *readings):
            if any(type(s[k]) not in (int, float) or not 0 <= s[k] < 1e11 for k in ('boot_s', 'mono_s')):
                raise ValueError('invalid clock')


def state(mode, rows, report, apss):
    settling, before, entry, _, first, p30, p60 = rows
    item = report['firmware'][mode]
    end = first
    if mode == 'adsp' and 'sleep_overlap_s' not in item:
        # A new closed pair, not an adjustment of the open accumulator.
        item = edges['extended_adsp'](rows, report)
        end = p30
    old, new = (battery['counter_fields'](r, mode) for r in (before, end))
    if ('sleep_overlap_s' not in item or item['count_delta'] <= 0
            or old != battery['counter_fields'](settling, mode)
            or any(new != battery['counter_fields'](r, mode) for r in (p30, p60))):
        raise ValueError('need positive deltas and stable flanking reads')
    # Check histories including at least one tick per completed interval.
    # Discard the APSS-relative result: the cost model uses OS overlap only.
    window['occupancy'](*apss, new, old)
    stamp = end['firmware'][mode]
    since_entry = stamp['mono_s'] + stamp['read_s'] - int(entry['__MONOTONIC_TIMESTAMP']) / 1e6
    if (new['Last Exited At'] - apss[1]) / edges['HZ'] > since_entry + 1:
        raise ValueError('exit after sample')
    overlap = item['sleep_overlap_s']
    n = item['count_delta']
    return {'endpoint': end['kind'], 'sample_s': item['sample_s'], 'count_delta': n,
            'count_per_sample_s': n / item['sample_s'], 'mean_completed_ms': item['duration_s'] * 1000 / n,
            'awake_limit_s': overlap['awake_limit'], 'within_os_sleep_s': [overlap['min'], overlap['max']]}


def project(rows, profile):
    report = battery['replay'](rows)  # validates the optional key before projection
    rows = [r for r in rows if r.get('kind') != 'power-key']
    if (len(rows) != 7 or report.get('requested_topology', 'bare') != profile
            or report['os_sleep_s'] < 60 or report['exit_to_first_s'] > 1 or set(report['flags']) - DIAGNOSTIC):
        raise ValueError('need one complete stable cycle for the requested role')
    validate_samples(rows)
    primary = edges['sensitivity'](rows, report)
    if any(primary[k]['drop_uWh'] < 0 for k in ('first_to_30s', '30s_to_60s')):
        raise ValueError('BAT1 rose after resume')
    a, b, _ = window['closed'](report['firmware']['apss']['after'])
    # Validate APSS like the other histories; its counts are not a model term.
    states = {m: state(m, rows, report, (a, b)) for m in battery['MODES']}
    return {'cycle_flags': report['flags'], 'initiating_press_recorded': 'press_to_entry_s' in report,
            'os_sleep_s': report['os_sleep_s'], 'BAT1_drop_uWh': primary['drop_uWh'],
            'BAT1_awake_range_s': primary['awake_range_s'], 'pmic_minus_sam_uWh': report['pmic_minus_sam_uWh'],
            'modes': {m: states[m] for m in MODES}}


def sensitivity(a, b, ratios):
    # If 0 <= B_i <= K * A_i for every feature, the same holds for ANY
    # nonnegative fixed linear combination. No need to fit coefficients.
    k = max(ratios.values())
    gap = max(0, b['BAT1_drop_uWh'] - k * a['BAT1_drop_uWh'])
    # Give A all its loss for sleep. These are ALTERNATIVE necessary
    # conditions: exact losses vs. attributing none of B's loss to awake.
    return {'max_ratio': k, 'limiting_terms': [name for name, v in ratios.items() if v == k],
            'exact_drops': {'B_awake_mean_min_W': gap * 0.0036 / b['BAT1_awake_range_s'][1]},
            'zero_B_awake_energy': {'required_drop_error_bound_uWh': gap / (1 + k)}}


def bounds(a, b):
    ratios = {'os_sleep': b['os_sleep_s'] / a['os_sleep_s']}
    counts = {}
    for mode in MODES:
        x, y = a['modes'][mode], b['modes'][mode]
        lo, hi = x['within_os_sleep_s']
        low, high = y['within_os_sleep_s']
        if lo <= 0 or hi >= a['os_sleep_s']:
            raise ValueError('no finite bound for a state or its complement')
        ratios[mode + '_inside'] = high / lo
        ratios[mode + '_outside'] = (b['os_sleep_s'] - low) / (a['os_sleep_s'] - hi)
        # A proxy only. No lower bound on the fraction of counts in sleep.
        counts[mode + '_whole_pair_count'] = y['count_delta'] / x['count_delta']
    return {'BAT1_drop_ratio': b['BAT1_drop_uWh'] / a['BAT1_drop_uWh'],
            'feature_ratio_upper': ratios | counts, 'time_only': sensitivity(a, b, ratios),
            'time_and_whole_pair_counts': sensitivity(a, b, ratios | counts)}


def check_sequence(earlier, later):
    end, start = earlier[-1], later[0]
    _, _, sleep = battery['elapsed'](end, start)
    extra = int(start['counters']['success']) - int(end['counters']['success'])
    last = [end['power'][k] for k in battery['GAUGES']] + [end['firmware'][m] for m in battery['MODES']]
    if (any(start[k] != end[k] for k in ('kernel', 'current', 'booted'))
            or extra < 0 or int(start['counters']['fail']) < int(end['counters']['fail'])
            or (not extra and abs(sleep) > 0.01)
            or any(start[k] <= s[k] + s['read_s'] for s in last for k in ('boot_s', 'mono_s'))):
        raise ValueError('inconsistent cycles on one boot')
    for mode in battery['MODES']:
        old, new = (battery['counter_fields'](r, mode) for r in (end, start))
        if old != new:
            # No open endpoints survive project(). Check all intervening
            # intervals too, including the minimum one tick per new count.
            window['occupancy'](old['Last Exited At'], new['Last Exited At'], new, old)


def analyze(bare, dp2):
    a, b = project(bare, 'bare'), project(dp2, 'dp2-only')
    same_boot = bare[0]['boot_id'] == dp2[0]['boot_id']
    if same_boot:
        check_sequence(*sorted((bare, dp2), key=lambda r: r[0]['mono_s']))
    return {'basis': 'conditional_only', 'same_boot': same_boot, 'same_system': bare[0]['current'] == dp2[0]['current'],
            'A_bare': a, 'B_dp2_only': b, 'B_over_A': bounds(a, b)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bare', type=Path)
    parser.add_argument('dp2_only', type=Path)
    args = parser.parse_args(argv)
    try:
        bare, ha = read_cycle(args.bare)
        dp2, hb = read_cycle(args.dp2_only)
        report = analyze(bare, dp2)
        report['A_bare']['cycle_sha256'] = ha
        report['B_dp2_only']['cycle_sha256'] = hb
        print(json.dumps(report, allow_nan=False, indent=2))
    except (OSError, ValueError, KeyError, IndexError, AttributeError, TypeError, ArithmeticError, RecursionError):
        parser.exit(2, 'Scaling unavailable: check both receipts, roles, clocks, counters and meter windows.\n')


if __name__ == '__main__':
    main()
