#!/usr/bin/env python3
"""Compare denali-power-snapshot.sh captures from one attended suspend cycle."""

import argparse
import json
from pathlib import Path
import re

POWER = '/sys/class/power_supply/'
STATS = '/sys/power/suspend_stats/'
OFFSET = 'boottime_minus_monotonic_ns'
USB_VERSION = 'usb_inventory_version'
USB_KEY = re.compile(r'^/sys/bus/usb/devices/([^/]+)/(idVendor|idProduct|sysfs_path)$')
MODES = ('cxsd', 'aosd', 'ddr')
SUBSYSTEMS = ('adsp', 'adsp_island', 'apss', 'cdsp', 'soccp')
FIELD = re.compile(r'^(Count|Last Entered At|Last Exited At|Accumulated Duration):\s*(\d+)\s*$')
HEADER = re.compile(r'^--- /sys/kernel/debug/(qcom_stats|rpmh_stats)/(\w+) ---$')
DDR_HEADER = '--- /sys/kernel/debug/qcom_stats/ddr_stats ---'
DDR_LPM = re.compile(r'^DDR LPM Stat Name:(0x[0-9a-f]+)\s+count:(\d+)\s+Duration \(ticks\):(\d+)$')
GENPD_HEADER = re.compile(r'^--- /sys/kernel/debug/pm_genpd/([^/]+)/([^/]+) ---$')
DOMAINS = ('power-domain-system', 'power-domain-cpu-cluster0', 'power-domain-cpu-cluster1',
           'power-domain-cpu-cluster2', 'gpu_cx_gdsc', 'gpu_gx_gdsc', 'gcc_ufs_phy_gdsc',
           'gcc_ufs_mem_phy_gdsc')
STATE_COLUMNS = ('State', 'Time(ms)', 'Usage', 'Rejected', 'Above', 'Below', 'S2idle')


def snapshots(text):
    captures = []
    capture = None
    source = None
    domain_section = None
    ddr_section = False
    for line in text.splitlines():
        if line.startswith('utc='):
            capture = {'values': {'utc': line[4:]}, 'counters': {}, 'genpd': {}}
            captures.append(capture)
            source = None
            domain_section = None
            ddr_section = False
        if capture is None:
            continue
        if line.startswith('--- '):
            ddr_section = line == DDR_HEADER
            if ddr_section:
                if 'ddr_lpm' in capture:
                    raise ValueError('duplicate DDR detail section')
                capture['ddr_lpm'] = []
            match = HEADER.fullmatch(line) if not ddr_section else None
            source = match.groups() if match else None
            if source is not None:
                if source in capture['counters']:
                    raise ValueError(f'duplicate residency section: {source}')
                capture['counters'][source] = {}
            domain_section = None
            if m := GENPD_HEADER.fullmatch(line):
                domain_section = m.groups()
                if domain_section in capture['genpd']:
                    raise ValueError(f'duplicate genpd section: {domain_section}')
                capture['genpd'][domain_section] = []
        elif ddr_section and '=' not in line and line.strip():
            capture['ddr_lpm'].append(line)
        elif domain_section is not None and '=' not in line:
            if line.strip():
                capture['genpd'][domain_section].append(line)
        elif source is not None and (match := FIELD.fullmatch(line)):
            field, value = match.groups()
            counters = capture['counters'][source]
            if field in counters:
                raise ValueError(f'duplicate residency field: {source} {field}')
            counters[field] = int(value)
        elif '=' in line:
            key, value = line.split('=', 1)
            if key in ('boot_id', 'release', OFFSET, USB_VERSION) or key.startswith(('/sys/',)):
                if key in capture['values']:
                    raise ValueError(f'duplicate snapshot field: {key}')
                capture['values'][key] = value
    return captures


def probe_mode(before, after, mode):
    sources = [{source for source, name in s['counters'] if name == mode} for s in (before, after)]
    if not all(sources):
        return {'status': 'missing'}
    if sources[0] != sources[1] or len(sources[0]) != 1:
        return {'status': 'ambiguous_source', 'sources': [sorted(s) for s in sources]}
    source = next(iter(sources[0]))
    b, a = (s['counters'][source, mode] for s in (before, after))
    fields = ('Count', 'Last Entered At', 'Last Exited At', 'Accumulated Duration')
    if not all(field in sample for sample in (b, a) for field in fields):
        return {'status': 'unreadable', 'source': source}
    count = a['Count'] - b['Count']
    ticks = a['Accumulated Duration'] - b['Accumulated Duration']
    # qcom_print_stats() adds live elapsed ticks for an open interval.
    # A drop across such reads is not sufficient evidence of a raw reset.
    open_at_sample = [s['Last Entered At'] > s['Last Exited At'] for s in (b, a)]
    adjusted = source == 'qcom_stats' and any(open_at_sample)
    if count < 0 or (ticks < 0 and not adjusted):
        status = 'counter_reset_or_wrap'
    elif ticks < 0:
        status = 'incomparable_adjusted_duration'
    elif count > 0 and ticks > 0:
        status = 'advanced'
    elif count == ticks == 0 and b == a:
        status = 'unchanged'
    else:
        status = 'inconclusive'
    result = {'status': status, 'source': source, 'count_delta': count, 'duration_ticks_delta': ticks,
              'before': b, 'after': a}
    if adjusted:
        result['open_interval_at_sample'] = open_at_sample
    return result


def state_rows(lines):
    if not lines or tuple(lines[0].split()) != STATE_COLUMNS:
        return None
    rows = {}
    for line in lines[1:]:
        label, *tokens = line.split()
        if (not re.fullmatch(r'S[0-9]+', label) or label in rows or
                len(tokens) != 6 or not all(re.fullmatch(r'[0-9]+', token) for token in tokens)):
            return None
        # Report counter deltas only; idle time uses a different clock and
        # per-state Time(ms) formatting is not a hardware measurement.
        rows[label] = dict(zip(STATE_COLUMNS[2:], map(int, tokens[1:])))
    return rows or None


def compare_genpd(before, after):
    domains = {}
    for domain in DOMAINS:
        b, a = (s['genpd'] for s in (before, after))
        key = (domain, 'idle_states')
        old, new = state_rows(b.get(key)), state_rows(a.get(key))
        if key not in b or key not in a:
            result = {'status': 'missing'}
        elif not old or not new:
            result = {'status': 'unreadable'}
        elif old.keys() != new.keys():
            result = {'status': 'different_states'}
        else:
            delta = {state: {field: new[state][field] - value for field, value in row.items()}
                     for state, row in old.items()}
            values = [v for row in delta.values() for v in row.values()]
            status = ('counter_reset_or_wrap' if any(v < 0 for v in values) else
                      'advanced' if any(values) else 'unchanged')
            result = {'status': status, 'state_counter_delta': delta}
        for prop in ('current_state', 'devices'):
            if (domain, prop) in b or (domain, prop) in a:
                result[prop] = [sample.get((domain, prop)) for sample in (b, a)]
        domains[domain] = result
    return domains


def ddr_lpm_rows(lines):
    rows = {}
    for line in lines:
        if line.startswith('DDR Freq '):
            continue  # frequency bins are not low-power state counters
        match = DDR_LPM.fullmatch(line)
        if not match or match[1] in rows:
            return None
        rows[match[1]] = tuple(map(int, match.groups()[1:]))
    return rows or None


def compare_ddr_lpm(before, after, aggregate):
    if not all('ddr_lpm' in s for s in (before, after)):
        return {'status': 'missing'}
    old, new = (ddr_lpm_rows(s['ddr_lpm']) for s in (before, after))
    if not old or not new:
        return {'status': 'unreadable'}
    if old.keys() != new.keys():
        return {'status': 'different_modes'}
    modes = {}
    for mode, (count, ticks) in old.items():
        dc, dt = new[mode][0] - count, new[mode][1] - ticks
        status = ('counter_reset_or_wrap' if dc < 0 or dt < 0 else
                  'advanced' if dc or dt else 'unchanged')
        modes[mode] = {'status': status, 'count_delta': dc, 'duration_ticks_delta': dt}
    result = {'status': 'compared', 'modes': modes}
    if (aggregate['status'] == 'advanced' and aggregate.get('source') == 'qcom_stats' and
            all(m['status'] != 'counter_reset_or_wrap' for m in modes.values())):
        exit_delta = aggregate['after']['Last Exited At'] - aggregate['before']['Last Exited At']
        if exit_delta > 0:
            # Firmware can commit the preceding interval on transition. This
            # reconciliation is not a rate or a current suspend-window total.
            total = sum(m['duration_ticks_delta'] for m in modes.values())
            result['aggregate_exit_window'] = {'exit_delta_ticks': exit_delta,
                                               'sum_detail_delta_ticks': total,
                                               'difference_ticks': exit_delta - total}
    return result


def compare_usb(before, after):
    if not all(s.get(USB_VERSION) == '1' for s in (before, after)):
        return {'status': 'unrecorded'}
    inventories = []
    for sample in (before, after):
        devices = {}
        for key, value in sample.items():
            if match := USB_KEY.fullmatch(key):
                devices.setdefault(match[1], {})[match[2]] = value
        rows = set()
        for fields in devices.values():
            vid, pid, path = (fields.get(key, '') for key in ('idVendor', 'idProduct', 'sysfs_path'))
            if not all(re.fullmatch(r'[0-9a-fA-F]{4}', id_) for id_ in (vid, pid)) or not path.startswith('/sys/devices/'):
                return {'status': 'incomplete'}
            rows.add((path, f'{vid.lower()}:{pid.lower()}'))
        inventories.append(rows)
    old, new = inventories
    return {'status': 'unchanged' if old == new else 'changed',
            'before': sorted(old), 'after': sorted(new),
            'removed': sorted(old - new), 'added': sorted(new - old)}


def compare_energy(before, after):
    """Retain both gauges without treating them as calibrated or interchangeable."""
    gauges = {}
    for name in ('BAT1', 'qcom-battmgr-bat'):
        rows = [{k: sample.get(f'{POWER}{name}/{k}')
                 for k in ('status', 'capacity', 'energy_now', 'energy_full')}
                for sample in (before, after)]
        valid = all(re.fullmatch(r'[0-9]+', row[k] or '')
                    for row in rows for k in ('capacity', 'energy_now', 'energy_full'))
        flags = []
        delta = None
        if valid:
            caps, energy, full = ([int(row[k]) for row in rows]
                                  for k in ('capacity', 'energy_now', 'energy_full'))
            delta = energy[0] - energy[1]
            if any(c >= 99 or e >= f for c, e, f in zip(caps, energy, full)):
                flags.append('at_or_near_full')
            if full[0] != full[1]:
                flags.append('full_reference_changed')
            if not delta:
                flags.append('no_reported_energy_change')
            if not all(row['status'] == 'Discharging' for row in rows):
                flags.append('not_both_discharging')
        else:
            flags.append('missing_or_invalid')
        gauges[name] = {'samples': rows, 'reported_drop_uWh': delta, 'flags': flags}
    return gauges


def compare(before, after):
    b, a = (s['values'] for s in (before, after))
    boot = b.get('boot_id')
    if not boot or boot != a.get('boot_id') or not b.get('release') or b.get('release') != a.get('release'):
        raise ValueError('snapshots must be from the same identifiable boot and kernel')
    try:
        success, fail, suspended = (int(a[key]) - int(b[key]) for key in (STATS+'success', STATS+'fail', OFFSET))
    except KeyError as exc:
        raise ValueError(f'missing OS suspend evidence: {exc.args[0]}') from None
    if (success, fail) != (1, 0) or suspended <= 0:
        raise ValueError(f'not one verified OS suspend: success_delta={success} fail_delta={fail} sleep_ns={suspended}')
    modes = {mode: probe_mode(before, after, mode) for mode in MODES}
    statuses = [entry['status'] for entry in modes.values()]
    if all(status == 'unchanged' for status in statuses):
        result = 'no_counter_advance'
    elif all(status in ('advanced', 'unchanged') for status in statuses):
        result = 'counter_advance'
    else:
        result = 'inconclusive'
    return {
        'boot_id': boot, 'snapshot_utc': [b['utc'], a['utc']],
        'os_suspended_ns': suspended, 'wake_irq': a.get('/sys/power/pm_wakeup_irq'),
        'residency': result, 'modes': modes,
        # Preserve the opaque firmware IDs and keep this auxiliary table
        # outside the established CXSD/AOSD/DDR acceptance gate.
        'ddr_lpm_detail': compare_ddr_lpm(before, after, modes['ddr']),
        # Subsystem entries span the full sampling interval, including awake
        # edges. Do not promote them to SoC residency or infer a wake rate.
        'subsystems': {name: probe_mode(before, after, name) for name in SUBSYSTEMS},
        # Do not estimate watts from snapshots: charging/settling and awake time may differ.
        'BAT1_energy_uWh': [s.get(POWER+'BAT1/energy_now') for s in (b, a)],
        'BAT1_status': [s.get(POWER+'BAT1/status') for s in (b, a)],
        'ADP1_online': [s.get(POWER+'ADP1/online') for s in (b, a)],
        'energy_gauges': compare_energy(b, a),
        'usb_topology': compare_usb(b, a),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('files', type=Path, nargs='+', help='one log with two snapshots, or one file per snapshot (before, then after)')
    parser.add_argument('--genpd', action='store_true', help='also report Linux genpd state counter deltas (not hardware residency)')
    args = parser.parse_args()
    try:
        captures = [snapshots(path.read_text()) for path in args.files]
        if [len(items) for items in captures] not in ([2], [1, 1]):
            raise ValueError('expected exactly two snapshots; use one log or two single-snapshot files')
        before, after = (item for group in captures for item in group)
        report = compare(before, after)
        if args.genpd:
            report['linux_genpd_accounting'] = compare_genpd(before, after)
        print(json.dumps(report, indent=2))
    except (ValueError, OSError) as exc:
        parser.exit(2, f'invalid suspend comparison: {exc}\n')


if __name__ == '__main__':
    main()
