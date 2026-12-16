"""Offline, conditional occupancy bounds inside one closed Denali APSS interval.

Not a replacement for paired OS sleep measurements. Assumes one shared tick
origin, complete non-overlapping intervals per mode, no resets or carry-in.
"""

import argparse
import hashlib
import json
import math
import runpy
from pathlib import Path

battery = runpy.run_path(str(Path(__file__).with_name('denali-battery-cycle.py')))
HZ = battery['TICKS_PER_S']
MODES = ('cxsd', 'aosd', 'ddr', 'adsp')


def closed(fields):
    """Check the single-snapshot model, including the already completed history."""
    if not battery['valid_counter'](fields):
        raise ValueError('missing_or_invalid_counter')
    count = fields['Count']
    c, d, total = (fields[k] for k in ('Last Entered At', 'Last Exited At', 'Accumulated Duration'))
    if c > d:
        # qcom_print_stats adds elapsed ticks for an open interval.
        raise ValueError('open_interval')
    if not (count or c or d or total):
        raise ValueError('empty_counter')
    prior = total - (d - c)
    if not count or c == d or not count - 1 <= prior <= c or (count == 1 and prior):
        raise ValueError('inconsistent_history')
    return c, d, prior


def bounds(a, b, c, d, prior, *, earliest=0):
    """Last mode interval [c,d), earlier occupancy prior in [earliest,c). All units ticks."""
    if not (0 <= earliest <= a < b and earliest <= c < d and 0 <= prior <= c - earliest):
        raise ValueError('impossible_window')
    last = max(0, min(b, d) - max(a, c))
    inside = max(0, min(b, c) - a)
    outside = c - earliest - inside
    return last + max(0, prior - outside), last + min(prior, inside)


def occupancy(a, b, fields, earlier=None):
    c, d, prior = closed(fields)
    earliest = 0
    if earlier is not None:
        # At the earlier read the previous interval must already be closed
        # before this APSS entry. Never silently fall back to an unpaired
        # model if the pair has moved backwards, is open or is incomplete.
        if not battery['valid_counter'](earlier):
            raise ValueError('missing_or_invalid_counter')
        if any(earlier.values()):
            _, earliest, _ = closed(earlier)
        if earliest > a:
            raise ValueError('previous_exit_after_apss_entry')
        if earlier == fields:
            return 0, 0
        n = fields['Count'] - earlier['Count']
        prior -= earlier['Accumulated Duration']
        if n <= 0 or prior < n - 1 or (n == 1 and prior):
            raise ValueError('inconsistent_pair')
    return bounds(a, b, c, d, prior, earliest=earliest)


def archived(text, after, follow_up):
    """One legacy readout: date (not a timing source), release, path:value headers, debugfs sections."""
    _, kernel, *lines = text.splitlines()
    meta, counters = {}, {}
    source = None
    for line in lines:
        if match := battery['readout']['HEADER'].fullmatch(line):
            source = match[2]
            if match[1] != 'qcom_stats' or source in counters:
                raise ValueError('duplicate or unexpected counter source')
            counters[source] = {}
        elif source is None:
            key, sep, value = line.partition(':')
            if not sep or not key.startswith('/') or key in meta:
                raise ValueError('unexpected or duplicate metadata')
            meta[key] = value
        else:
            field = battery['readout']['FIELD'].fullmatch(line)
            if not field or field[1] in counters[source]:
                raise ValueError('unexpected or duplicate residency field')
            counters[source][field[1]] = int(field[2])
    uptime = float(meta['/proc/uptime'].split()[0])
    if (kernel != after['kernel'] or meta['/proc/sys/kernel/random/boot_id'] != after['boot_id']
            or any(meta['/sys/power/suspend_stats/' + k] != after['counters'][k] for k in ('success', 'fail'))
            or not math.isfinite(uptime) or uptime < follow_up['boot_s']):
        raise ValueError('not a later snapshot from this boot and suspend cycle')
    return counters, uptime


def analyze(rows, late=None):
    report = battery['replay'](rows)
    sleep = report['os_sleep_s']
    after, = [r for r in rows if r.get('kind') == 'first-resume']
    before, = [r for r in rows if r.get('kind') == 'before']
    if sleep < 60 or 'long_awake_boundary' in report['flags']:
        raise ValueError('need a minute-scale or longer cycle with close sample boundaries')
    if late is not None:
        if (len(rows) != 5 or rows[-1]['kind'] != 'resume-plus-30s' or 'firmware' in before or 'firmware' in after
                or any(before['counters'][k] != '0' for k in ('success', 'fail'))):
            raise ValueError('a late snapshot is only for the unpaired first-cycle archive')
        counters, read_at = archived(late, after, rows[-1])
    else:
        if (not report['apss_alignment'] or 'apss_sleep_mismatch' in report['flags']
                or rows[0]['kind'] != 'settling' or rows[-1]['kind'] != 'resume-plus-60s'):
            raise ValueError('need the complete paired cycle and APSS cross-check')
        counters = {mode: battery['counter_fields'](after, mode) for mode in ('apss', *MODES)}
    a, b, prior = closed(counters.get('apss'))
    width = b - a
    if abs(width / HZ - sleep) > 1 or (late is not None and prior / HZ >= sleep - 1):
        raise ValueError('no unique long APSS interval matching OS sleep')
    result = {'basis': 'late_unpaired' if late is not None else 'paired',
              'os_sleep_s': sleep, 'last_closed_apss_ticks': width,
              'apss_minus_os_s': width / HZ - sleep, 'modes': {}}
    for mode in MODES:
        fields = counters.get(mode)
        earlier = None
        if late is None:
            pair = report['firmware'][mode]
            if 'sample_fraction' not in pair:
                result['modes'][mode] = {'excluded': 'open_or_unverified_pair'}
                continue
            earlier = battery['counter_fields'](before, mode)
            stamp = after['firmware'][mode]
            read_at = stamp['boot_s'] + stamp['read_s']
        try:
            low, high = occupancy(a, b, fields, earlier)
            # Relative check only: the SoC timer can start before Linux.
            if (fields['Last Exited At'] - b) / HZ > read_at - after['boot_s'] + report['exit_to_first_s'] + 1:
                raise ValueError('exit_after_snapshot')
        except ValueError as exc:
            result['modes'][mode] = {'excluded': str(exc)}
            continue
        result['modes'][mode] = {'within_apss_ticks': [low, high], 'within_apss_s': [low / HZ, high / HZ],
                                 'apss_fraction': [low / width, high / width], 'outside_mode_min_s': (width - high) / HZ}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cycle', type=Path, help='completed battery JSONL')
    parser.add_argument('--late', type=Path, help='original first-cycle archive only: same-boot counters.txt')
    args = parser.parse_args()
    try:
        raw = args.cycle.read_bytes()
        rows = [json.loads(line) for line in raw.splitlines()]
        late = args.late.read_bytes() if args.late else None
        result = analyze(rows, late.decode() if late is not None else None)
        result['cycle_sha256'] = hashlib.sha256(raw).hexdigest()
        if late is not None:
            result['late_sha256'] = hashlib.sha256(late).hexdigest()
        print(json.dumps(result, allow_nan=False, indent=2))
    except (OSError, ValueError, KeyError, IndexError, AttributeError, TypeError, OverflowError) as exc:
        parser.exit(2, f'APSS analysis unavailable: {exc}\n')


if __name__ == '__main__':
    main()
