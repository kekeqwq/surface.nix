"""Offline sensitivity checks for a complete paired Denali battery cycle.

Keep the original flags. Neither an awake power requirement nor an extended
ADSP counter pair is an estimate of sleep power or a qualification result.
"""

import argparse
import hashlib
import json
import runpy
from pathlib import Path

window = runpy.run_path(str(Path(__file__).with_name('denali-apss-window.py')))
battery = window['battery']
HZ = battery['TICKS_PER_S']


def awake_interval(start, end):
    a, b = (r['power']['BAT1'] for r in (start, end))
    if not battery['timely'](start, a) or not battery['timely'](end, b):
        raise ValueError('mistimed BAT1 comparison')
    seconds, _, sleep = battery['elapsed'](a, b)
    if abs(sleep) > 0.01 or a['energy_full'] != b['energy_full']:
        raise ValueError('invalid awake comparison')
    drop = int(a['energy_now']) - int(b['energy_now'])
    result = {'sample_s': seconds, 'drop_uWh': drop}
    if drop > 0:
        result['interval_mean_W'] = drop * 0.0036 / seconds
    return result


def sensitivity(rows, report):
    settling, before, entry, exit_event, first, p30, p60 = rows
    gauge = report['gauges'].get('BAT1', {})
    if 'interval_mean_W' not in gauge or any(item['errors'] for item in report['follow_up']):
        raise ValueError('need a discharging BAT1 window and clean follow-ups')
    a, b = (r['power']['BAT1'] for r in (before, first))
    start, end = (int(r['__MONOTONIC_TIMESTAMP']) / 1e6 for r in (entry, exit_event))
    # Unknown point within each sysfs read. Not a bound on firmware staleness.
    awake = b['mono_s'] - a['mono_s']
    low, high = awake - a['read_s'], awake + b['read_s']
    if not 0 < low <= high:
        raise ValueError('invalid awake time')
    result = {'drop_uWh': gauge['drop_uWh'], 'sample_s': gauge['sample_s'],
              'read_start_to_entry_s': start - a['mono_s'], 'between_pm_edges_awake_s': end - start,
              'exit_to_read_start_s': b['mono_s'] - end, 'awake_range_s': [low, high],
              'settling': awake_interval(settling, before), 'first_to_30s': awake_interval(first, p30),
              '30s_to_60s': awake_interval(p30, p60), 'necessary_if_sleep_at_most': []}
    for target in (0.30, 0.20):
        budget = report['os_sleep_s'] * target / 3600
        # If the reported loss were exact, what would HAVE to be attributed
        # to awake time for sleep alone to be within this budget? Do not
        # subtract power_now or an adjacent awake interval to manufacture it.
        required = max(0, gauge['drop_uWh'] / 1e6 - budget)
        result['necessary_if_sleep_at_most'].append({
            'target_W': target, 'sleep_budget_Wh': budget, 'awake_min_Wh': required,
            'awake_mean_min_W': required * 3600 / high})
    return result


def extended_adsp(rows, report):
    _, before, entry, _, first, p30, p60 = rows
    main = report['firmware']
    if 'sleep_overlap_s' not in main['apss']:
        raise ValueError('missing_apss_alignment')
    if main['adsp'].get('open_interval_at_sample') != [False, True] or main['adsp']['status'] != 'advanced':
        raise ValueError('not_a_closed_to_open_pair')
    # Require independent closed endpoints, with a second unchanged read.
    # Never subtract the live-adjusted first-resume accumulator.
    for row in (first, p30, p60):
        for mode in ('apss', 'adsp'):
            if not battery['timely'](row, row.get('firmware', {}).get(mode)):
                raise ValueError('mistimed_follow_up')
        if battery['counter_fields'](row, 'apss') != main['apss']['after']:
            raise ValueError('apss_changed')
    old, live, final, check = (battery['counter_fields'](r, 'adsp') for r in (before, first, p30, p60))
    if final != check or not battery['valid_counter'](check):
        raise ValueError('adsp_not_stable')
    a, b, _ = window['closed'](main['apss']['after'])
    _, previous, _ = window['closed'](old)
    c, d, _ = window['closed'](final)
    pm_entry = int(entry['__MONOTONIC_TIMESTAMP']) / 1e6
    if not (previous <= a and old['Count'] < live['Count'] < final['Count']
            and previous < live['Last Exited At'] < live['Last Entered At'] < c
            and b < live['Last Entered At']):
        raise ValueError('inconsistent_adsp_edges')
    for r, edge in ((first, live['Last Entered At']), (p30, d)):
        # Generous ordering check: allow the entire awake part of PM plus
        # a second for clock alignment. Do not splice raw APSS and OS clocks.
        stamp = r['firmware']['adsp']
        if (edge - b) / HZ > stamp['mono_s'] + stamp['read_s'] - pm_entry + 1:
            raise ValueError('adsp_edge_after_sample')
    pair = battery['paired_counters'](before, p30, pm_entry)
    item = pair['adsp']
    if (item['status'] != 'advanced' or 'sample_fraction' not in item
            or item['duration_ticks_delta'] - (d - c) < item['count_delta'] - 1):
        raise ValueError('invalid_closed_adsp_pair')
    battery['add_sleep_bounds']({'apss': pair['apss'], 'adsp': item}, before, p30, report['os_sleep_s'])
    return {k: item[k] for k in ('count_delta', 'duration_ticks_delta', 'sample_s', 'duration_s', 'sleep_overlap_s')}


def compare_first(prior, late, rows, report, adsp):
    """A ceiling for the old OS sleep, NOT a reconstructed initial count or APSS fraction."""
    old = window['analyze'](prior, late)  # preserve all the first-cycle archive guards
    counters, uptime = window['archived'](late, prior[3], prior[-1])
    last, settling, before = prior[-1], rows[0], rows[1]
    if (any(last[k] != settling[k] for k in ('boot_id', 'kernel', 'current', 'booted'))
            or any(last['counters'][k] != settling['counters'][k] for k in ('success', 'fail'))
            or uptime >= settling['boot_s'] or abs(battery['elapsed'](last, settling)[2]) > 0.01):
        raise ValueError('not consecutive cycles of the same running system')
    # Require the actual late readout to match BOTH new preflights, not just
    # matching Linux suspend counts or a similar duration on another boot.
    for mode in battery['MODES']:
        if any(counters.get(mode) != battery['counter_fields'](r, mode) for r in (settling, before)):
            raise ValueError(f'{mode}: counter history changed between cycles')
    result = {'earlier_os_sleep_s': old['os_sleep_s'], 'modes': {}}
    for mode in window['MODES']:
        current = report['firmware'][mode]
        endpoint = 'first-resume'
        if mode == 'adsp' and 'sleep_overlap_s' not in current:
            current, endpoint = adsp, 'resume-plus-30s'
        if 'excluded' in old['modes'][mode] or 'sleep_overlap_s' not in current:
            result['modes'][mode] = {'excluded': 'missing_validated_bound'}
            continue
        # Even assigning the entire cumulative value to the earlier sleep
        # cannot exceed this ceiling. Both denominators are OS, not APSS.
        ceiling = min(1, counters[mode]['Accumulated Duration'] / HZ / old['os_sleep_s'])
        floor = current['sleep_overlap_s']['min'] / report['os_sleep_s']
        result['modes'][mode] = {
            'current_endpoint': endpoint, 'earlier_upper_fraction': ceiling,
            'current_lower_fraction': floor, 'difference_lower_percentage_points': (floor - ceiling) * 100,
        }
    return result


def analyze(rows, prior=None):
    report = battery['replay'](rows)
    # Only after replay validates the optional press, project back onto
    # the seven fixed measurement rows. Never discard an unexpected event.
    rows = [row for row in rows if row.get('kind') != 'power-key']
    if len(rows) != 7 or report['os_sleep_s'] < 60:
        raise ValueError('need one complete paired cycle of at least one minute')
    profile = report.get('requested_topology', 'bare')
    if (battery['stability'](*rows[:2], dp2_only=profile == 'dp2-only')
            or any(r.get(k) != rows[1].get(k) for r in rows[4:] for k in battery['TOPOLOGY_KEYS'])):
        raise ValueError('unstable preflight or changing topology')
    result = {'requested_topology': profile, 'os_sleep_s': report['os_sleep_s'], 'cycle_flags': report['flags']}
    for key, calculate in (('BAT1', sensitivity), ('adsp_before_to_plus_30s', extended_adsp)):
        try:
            result[key] = calculate(rows, report)
        except ValueError as exc:
            result[key] = {'excluded': str(exc)}
    if prior is not None:
        result['first_cycle_comparison'] = compare_first(*prior, rows, report, result['adsp_before_to_plus_30s'])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cycle', type=Path, help='completed paired denali-battery-cycle JSONL')
    parser.add_argument('--compare-first', type=Path, nargs=2, metavar=('JSONL', 'COUNTERS'),
                        help='first-cycle archive and late readout, immediately preceding this paired cycle')
    args = parser.parse_args()
    try:
        raw = args.cycle.read_bytes()
        prior = None
        if args.compare_first:
            earlier, late = (path.read_bytes() for path in args.compare_first)
            prior = [json.loads(line) for line in earlier.splitlines()], late.decode()
        result = analyze([json.loads(line) for line in raw.splitlines()], prior)
        result['cycle_sha256'] = hashlib.sha256(raw).hexdigest()
        if prior is not None:
            result['first_cycle_comparison'].update(earlier_sha256=hashlib.sha256(earlier).hexdigest(),
                                                    counters_sha256=hashlib.sha256(late).hexdigest())
        print(json.dumps(result, allow_nan=False, indent=2))
    except (OSError, ValueError, KeyError, IndexError, AttributeError, TypeError, OverflowError) as exc:
        parser.exit(2, f'Boundary analysis unavailable: {exc}\n')


if __name__ == '__main__':
    main()
