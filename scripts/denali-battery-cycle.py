"""Denali OLED: check, passively observe one owner-initiated deep cycle, or replay JSONL.

Never requests sleep, arms a wakeup, changes policy or captures input events.
The default operation is a single read-only snapshot. No automatic qualification.
"""
import argparse
import json
import math
import os
import re
import runpy
import selectors
import subprocess
import time
from datetime import datetime
from pathlib import Path

readout = runpy.run_path(str(Path(__file__).with_name('denali-suspend-readout.py')))
SYS = Path('/sys')
GAUGES = ('BAT1', 'qcom-battmgr-bat')
INPUTS = ('ADP1', 'qcom-battmgr-ac', 'qcom-battmgr-usb', 'qcom-battmgr-wls')
MODES = ('apss', 'cxsd', 'aosd', 'ddr', 'adsp')
TICKS_PER_S = 19_200_000  # Denali X1E, not a generic Qualcomm timebase
ENTRY, EXIT = 'PM: suspend entry (deep)', 'PM: suspend exit'
JOURNAL_FIELDS = ('MESSAGE', '_BOOT_ID', '__MONOTONIC_TIMESTAMP', '__REALTIME_TIMESTAMP')


def read(path):
    try:
        return path.read_text().strip()
    except OSError:
        return None


def clock():
    start = time.monotonic()
    boot = time.clock_gettime(time.CLOCK_BOOTTIME)
    return {'boot_s': boot, 'mono_s': (start + time.monotonic()) / 2}


def sample(path):
    # Keep the time of each read, not the time at which the JSON was written.
    stamp = clock()
    value = read(path)
    return value, {**stamp, 'read_s': time.monotonic() - stamp['mono_s']}


def firmware(mode):
    raw, stamp = sample(SYS / 'kernel/debug/qcom_stats' / mode)
    if raw is None:
        return None
    fields = {}
    for line in raw.splitlines():
        match = readout['FIELD'].fullmatch(line)
        if not match or match[1] in fields:
            return {'error': 'unexpected counter format'}
        fields[match[1]] = int(match[2])
    return {'fields': fields, **stamp}


def policy():
    # Inspect the actual suspend unit, not just the release suffix or a flake input.
    unit = subprocess.check_output(['systemctl', 'show', 'systemd-suspend.service',
                                    '-p', 'ExecStartPre', '-p', 'Requires'], text=True, timeout=5)
    platform = SYS / 'bus/platform/devices'
    touch = read(SYS / 'bus/spi/devices/spi0.0/behavior_stats') or ''
    return {
        'board': (read(SYS / 'firmware/devicetree/base/compatible') or '').split('\0')[0],
        'acwake': read(SYS / 'module/qcom_glink_smem/parameters/denali_deep_ac_wake_compare'),
        'gmu': (platform / '3d6a000.gmu/driver').resolve().name,
        'gcc': read(platform / '100000.clock-controller/state_synced'),
        'gpucc': read(platform / '3d90000.clock-controller/state_synced'),
        'touch_sleep': read(SYS / 'module/mshw0485_touch/parameters/pm_sleep_mode'),
        'touch_ready': 'mode_enabled=1' in touch.splitlines(),
        'wsa_wait': bool(re.search(r'denali-fullio-suspend\.py prepare [^;]+ --wait-wsa-idle\b', unit)),
        'key_policy': any('denali-power-key-wake.service' in line.split('=', 1)[1].split()
                          for line in unit.splitlines() if line.startswith('Requires=')),
        'pmic_key': read(SYS / 'bus/platform/drivers/pm8941-pwrkey/c42d000.spmi:pmic@0:pon@1300:pwrkey/power/wakeup'),
        # The required oneshot applies these permissions just before suspend.
        'wake': {dev: read(platform / dev / 'power/wakeup')
                 for dev in ('a600000.usb', 'a800000.usb', 'gpio-keys')},
    }


def snapshot(kind):
    row = {'kind': kind, 'wall': datetime.now().astimezone().isoformat(), **clock()}
    power = {}
    for name in GAUGES:
        energy, timing = sample(SYS / 'class/power_supply' / name / 'energy_now')
        power[name] = {'energy_now': energy, **timing}
    row['firmware'] = {mode: firmware(mode) for mode in MODES}
    for name in INPUTS:
        power[name] = {'online': read(SYS / 'class/power_supply' / name / 'online')}
    for name in GAUGES:
        for field in ('status', 'capacity', 'energy_full', 'voltage_now', 'power_now'):
            power[name][field] = read(SYS / 'class/power_supply' / name / field)
    irq = read(SYS / 'power/pm_wakeup_irq')
    displays = sorted(SYS.glob('class/drm/card*-*/status'))
    typec = sorted(SYS.glob('class/typec/port*'))
    row.update(
        power=power, kernel=os.uname().release, policy=policy(),
        boot_id=read(Path('/proc/sys/kernel/random/boot_id')),
        current=os.path.realpath('/run/current-system'), booted=os.path.realpath('/run/booted-system'),
        mem_sleep=read(SYS / 'power/mem_sleep'), pm_test=read(SYS / 'power/pm_test'),
        counters={k: read(SYS / 'power/suspend_stats' / k) for k in ('success', 'fail')},
        last_wake_irq=irq, irq_actions=read(SYS / 'kernel/irq' / irq / 'actions') if irq and irq.isdigit() else None,
        usb={p.name: [read(p / 'idVendor'), read(p / 'idProduct')]
             for p in sorted(SYS.glob('bus/usb/devices/*')) if ':' not in p.name},
        displays={p.parent.name: read(p) for p in displays},
        enabled={p.parent.name: read(p.parent / 'enabled') for p in displays},
        typec={p.name: read(p / 'orientation') for p in typec if re.fullmatch(r'port\d+', p.name)},
        attachments=[p.name for p in typec if re.search(r'-(partner|cable|plug)', p.name)],
    )
    return row


def bare(row):
    # The two hosts each expose one HS and one SS root hub. Missing is not empty.
    hubs = row.get('usb', {})
    displays = [(name.split('-', 1)[1], state, row.get('enabled', {}).get(name))
                for name, state in row.get('displays', {}).items()
                if re.fullmatch(r'card\d+-(?:eDP|DP)-\d+', name)]
    return (len(hubs) == 4 and all(re.fullmatch(r'usb\d+', name) for name in hubs)
            and list(hubs.values()).count(['1d6b', '0002']) == 2
            and list(hubs.values()).count(['1d6b', '0003']) == 2
            and len(displays) == 3
            and ('DP-1', 'disconnected', 'disabled') in displays
            and ('DP-2', 'disconnected', 'disabled') in displays
            and any(('eDP-1', 'connected', v) in displays for v in ('enabled', 'disabled'))
            and row.get('typec') == {'port0': 'unknown', 'port1': 'unknown'} and row.get('attachments') == [])


def battery_errors(row):
    power = row['power']
    errors = [name + ':not_offline' for name in INPUTS if power.get(name, {}).get('online') != '0']
    for name in GAUGES:
        values = power.get(name, {})
        if values.get('status') != 'Discharging':
            errors.append(name + ':not_discharging')
        try:
            percent, now, full = (int(values[k]) for k in ('capacity', 'energy_now', 'energy_full'))
            if not (0 <= percent <= 100 and 0 < now <= full):
                raise ValueError
        except (KeyError, ValueError, TypeError):
            errors.append(name + ':invalid_reading')
    return errors


def gap(row):
    sam, pmic = (row['power'][k] for k in GAUGES)
    return int(pmic['energy_now']) - int(sam['energy_now'])


def separated(row):
    # A screening guard for gross disagreement, not a meter accuracy claim.
    return abs(gap(row)) * 50 > min(int(row['power'][k]['energy_full']) for k in GAUGES)


def counter_fields(row, mode):
    return (row.get('firmware', {}).get(mode) or {}).get('fields', {})


def preflight(row):
    errors = battery_errors(row)
    if not errors:
        sam = row['power']['BAT1']
        if not 75 <= int(sam['capacity']) <= 90 or int(sam['energy_now']) < 36_000_000:
            errors.append('BAT1:outside_screen_range')
        if separated(row):
            errors.append('meter_gap_over_2pct')
    if not bare(row):
        errors.append('not_bare_or_incomplete_inventory')
    if (not row.get('boot_id') or not row['kernel'].endswith('-Surface')
            or row['current'] != row['booted'] or not row['current'].startswith('/nix/store/')
            or row['mem_sleep'] != 's2idle [deep]' or '[none]' not in (row['pm_test'] or '').split()
            or any(not (row['counters'].get(k) or '').isdigit() for k in ('success', 'fail'))):
        errors.append('daily_boot_or_pm_state')
    required = {'board': 'microsoft,denali-oled', 'acwake': 'Y', 'gmu': 'adreno_gmu', 'gcc': '1',
                'gpucc': '1', 'touch_sleep': 'off', 'touch_ready': True, 'wsa_wait': True,
                'key_policy': True, 'pmic_key': 'enabled'}
    errors.extend('policy:' + k for k, v in required.items() if row.get('policy', {}).get(k) != v)
    for mode in MODES:
        fields = counter_fields(row, mode)
        if set(fields) != {'Count', 'Last Entered At', 'Last Exited At', 'Accumulated Duration'}:
            errors.append('firmware:' + mode)
    return errors


def elapsed(first, last):
    dt = last['boot_s'] - first['boot_s']
    awake = last['mono_s'] - first['mono_s']
    if not math.isfinite(dt) or not math.isfinite(awake) or dt <= 0 or awake < 0 or awake > dt + 0.01:
        raise ValueError('invalid boottime/monotonic interval')
    return dt, awake, dt - awake


def stability(earlier, before):
    errors = preflight(earlier) + preflight(before)
    if errors:
        return sorted(set(errors))
    dt, _, suspended = elapsed(earlier, before)
    if not 55 <= dt <= 75 or abs(suspended) > 0.01 or any(
            earlier[k] != before[k] for k in ('boot_id', 'current', 'kernel', 'counters', 'usb', 'displays')):
        errors.append('not_one_stable_awake_minute')
    for name in GAUGES:
        a, b = (row['power'][name] for row in (earlier, before))
        drop = int(a['energy_now']) - int(b['energy_now'])
        if a['energy_full'] != b['energy_full'] or not 0 <= drop <= 500_000:
            errors.append(name + ':unstable_start')
    return errors


def sample_seconds(before, after, a, b):
    for row, stamp in ((before, a), (after, b)):
        offset = stamp['boot_s'] - row['boot_s']
        if (not 0 <= offset <= 2 or not 0 <= stamp['read_s'] <= 1
                or abs(stamp['mono_s'] - row['mono_s'] - offset) > 0.01):
            raise ValueError('stale, slow or mistimed sample')
    return elapsed(a, b)[0]


def paired_counters(before, after):
    def capture(row):
        return {'counters': {('qcom_stats', mode): fields for mode in MODES
                             if (fields := counter_fields(row, mode))}}

    old, new = capture(before), capture(after)
    result = {}
    for mode in MODES:
        entry = readout['probe_mode'](old, new, mode)
        result[mode] = entry
        if entry.get('open_interval_at_sample') or entry['status'] not in ('advanced', 'unchanged'):
            continue
        a, b = (row['firmware'][mode] for row in (before, after))
        if entry['status'] == 'advanced' and any(
                b['fields'][key] <= a['fields'][key] for key in ('Last Entered At', 'Last Exited At')):
            entry['status'] = 'stale_or_reset_edges'
            continue
        dt = sample_seconds(before, after, a, b)
        seconds = entry['duration_ticks_delta'] / TICKS_PER_S
        entry.update(sample_s=dt, duration_s=seconds)
        if seconds <= dt:
            entry['sample_fraction'] = seconds / dt
        else:
            entry['status'] = 'duration_exceeds_sample'
    return result


def replay(rows):
    # Also accept the initial Gen 52 JSONL. Do not fill its missing evidence
    # with a later debugfs dump, infer the IRQ name, or pretend it was bare.
    stable = rows[0] if rows and rows[0].get('kind') == 'settling' else None
    if stable:
        rows = rows[1:]
    kinds = ['before', None, None, 'first-resume', 'resume-plus-30s', 'resume-plus-60s']
    if len(rows) < 4 or [r.get('kind') for r in rows] != kinds[:len(rows)]:
        raise ValueError('expected exactly one sequence of samples and PM edges')
    before, start, end, after, *later = rows
    if (not before.get('boot_id') or before['current'] != before['booted']
            or not before['current'].startswith('/nix/store/') or not before['kernel']
            or any(before[k] != after[k] for k in ('boot_id', 'current', 'booted', 'kernel'))):
        raise ValueError('changed boot, system or kernel')
    for row in (before, after):
        if row['mem_sleep'] != 's2idle [deep]' or '[none]' not in row['pm_test'].split():
            raise ValueError('not in deep or PM test active')
    if any(int(after['counters'][k]) - int(before['counters'][k]) != delta
           for k, delta in [('success', 1), ('fail', 0)]):
        raise ValueError('not one successful suspend with zero failures')
    for row, expected in ((start, ENTRY), (end, EXIT)):
        if row['MESSAGE'] != expected or row['_BOOT_ID'] != before['boot_id'].replace('-', ''):
            raise ValueError('wrong journal boot or PM edges')
    first, last = [int(r['__MONOTONIC_TIMESTAMP']) / 1e6 for r in (start, end)]
    dt, awake, sleep = elapsed(before, after)
    if sleep <= 0 or not before['mono_s'] <= first < last <= after['mono_s']:
        raise ValueError('invalid sleep or journal timestamps outside samples')
    flags = stability(stable, before) if stable else ['no_settling_pair']
    if not bare(before) or not bare(after):
        flags.append('not_verified_bare')
    for key in ('usb', 'displays', 'typec', 'attachments'):
        if after.get(key) != before.get(key):
            flags.append(key + ':changed')
    if after.get('irq_actions') != 'pmic_pwrkey' or not (after.get('last_wake_irq') or '').isdigit():
        flags.append('power_key_not_verified')
    if after.get('policy', {}).get('wake') != dict.fromkeys(('a600000.usb', 'a800000.usb', 'gpio-keys'), 'disabled'):
        flags.append('wake_permissions_unverified')
    if after['mono_s'] - last > 1 or first - before['mono_s'] > 30:
        flags.append('long_awake_boundary')
    counters = paired_counters(before, after)
    flags.extend('unpaired:' + mode for mode, item in counters.items() if 'sample_fraction' not in item)
    report = {'sample_s': dt, 'os_sleep_s': sleep, 'awake_s': awake,
              'before_to_entry_s': first - before['mono_s'], 'exit_to_first_s': after['mono_s'] - last,
              'wake_irq': after.get('last_wake_irq'), 'irq_actions': after.get('irq_actions'),
              'firmware': counters, 'flags': flags, 'gauges': {}, 'follow_up': []}
    errors = [r['kind'] + ':' + e for r in (before, after) for e in battery_errors(r)]
    flags.extend(errors)
    if not errors:
        report['pmic_minus_sam_uWh'] = [gap(r) for r in (before, after)]
        for r in (before, after):
            if separated(r):
                flags.append(r['kind'] + ':meter_gap_over_2pct')
        for name in GAUGES:
            a, b = [r['power'][name] for r in (before, after)]
            drop = int(a['energy_now']) - int(b['energy_now'])
            data = report['gauges'][name] = {'drop_uWh': drop}
            if a['energy_full'] != b['energy_full'] or drop <= 0 or max(int(v['capacity']) for v in (a, b)) >= 99:
                flags.append(name + ':changed_full_plateau_or_no_drop')
                continue
            # The old receipt timestamps the whole snapshot, not each meter.
            seconds = sample_seconds(before, after, a, b) if stable or 'boot_s' in a or 'boot_s' in b else dt
            data.update(sample_s=seconds, interval_mean_W=drop * 0.0036 / seconds)
    for r, target in zip(later, (30, 60)):
        seconds, _, additional_sleep = elapsed(after, r)
        if (any(r[k] != after[k] for k in ('boot_id', 'current', 'booted', 'kernel', 'counters'))
                or abs(seconds - target) > 5 or abs(additional_sleep) > 0.01):
            raise ValueError('follow-up includes another sleep, wrong timing or changed boot')
        errors = battery_errors(r)
        for name in GAUGES:
            if r['power'].get(name, {}).get('energy_full') != after['power'].get(name, {}).get('energy_full'):
                errors.append(name + ':full_reference_changed')
        if any(after.get(k) != r.get(k) for k in ('usb', 'displays', 'typec', 'attachments')):
            errors.append('topology_changed')
        if r.get('policy') and not r['policy'].get('touch_ready'):
            errors.append('touch_not_ready')
        flags.extend(r['kind'] + ':' + e for e in errors)
        report['follow_up'].append({'after_s': seconds, 'errors': errors,
                                    'energy_uWh': {k: r['power'].get(k, {}).get('energy_now') for k in GAUGES}})
    if len(later) != 2:
        flags.append('incomplete_follow_up')
    return report


def events(stream, deadline):
    # CLOCK_MONOTONIC stops during suspend. No wakeup alarm and no sampling
    # loop. Avoid text buffering past a PM exit returned in the same read.
    with selectors.DefaultSelector() as selector:
        selector.register(stream, selectors.EVENT_READ)
        pending = b''
        while (remaining := deadline - time.monotonic()) > 0 and selector.select(remaining):
            chunk = os.read(stream.fileno(), 65536)
            if not chunk:
                break
            pending += chunk
            while b'\n' in pending:
                line, pending = pending.split(b'\n', 1)
                event = json.loads(line)
                yield {k: event[k] for k in JOURNAL_FIELDS}
    raise ValueError('no complete deep cycle within 90 awake seconds')


def observe(out):
    rows = []

    def emit(row):
        rows.append(row)
        print(json.dumps(row), file=out, flush=True)
        os.fsync(out.fileno())

    earlier = snapshot('settling')
    emit(earlier)
    if errors := preflight(earlier):
        raise ValueError(', '.join(errors))
    print('Leave the unplugged Surface awake and untouched for one minute.', flush=True)
    time.sleep(60)
    journal = ['journalctl', '-k', '-b', '0', '--no-pager']
    cursor = json.loads(subprocess.check_output(journal + ['-n', '1', '-o', 'json']))['__CURSOR']
    before = snapshot('before')
    emit(before)
    if errors := stability(earlier, before):
        raise ValueError(', '.join(errors))
    cmd = journal + ['--after-cursor=' + cursor, '--follow', '--lines=all', '-o', 'json',
                     '--grep=^PM: suspend (entry|exit)']
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, bufsize=0) as follower:
        try:
            print('Ready: press the physical power button once to suspend. Observer never requests sleep.', flush=True)
            messages = events(follower.stdout, time.monotonic() + 90)
            for expected in (ENTRY, EXIT):
                event = next(messages)
                emit(event)
                if event['MESSAGE'] != expected or event['_BOOT_ID'] != before['boot_id'].replace('-', ''):
                    raise ValueError('unexpected PM edge or boot')
            emit(snapshot('first-resume'))
            if rows[-1]['counters'] == before['counters']:
                raise ValueError('suspend counters did not advance')
        finally:
            follower.terminate()
    wake = rows[-1]['mono_s']
    for seconds in (30, 60):
        time.sleep(max(0, wake + seconds - time.monotonic()))
        emit(snapshot(f'resume-plus-{seconds}s'))
    return replay(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--replay', type=Path, metavar='JSONL', help='offline, no hardware or journal access')
    mode.add_argument('--observe', type=Path, metavar='NEW_JSONL', help='attended only; wait for manual power key')
    args = parser.parse_args()
    try:
        if args.replay:
            report = replay([json.loads(line) for line in args.replay.read_text().splitlines()])
        elif args.observe:
            if os.geteuid() != 0:
                parser.error('root access is required for the paired debugfs and kernel journal reads')
            with os.fdopen(os.open(args.observe, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'w') as out:
                report = observe(out)
        else:
            row = snapshot('check')
            errors = preflight(row)
            print(json.dumps({'sample': row, 'errors': errors}, indent=2))
            return 1 if errors else 0
        print(json.dumps(report, indent=2, allow_nan=False))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError) as exc:
        parser.exit(2, f'Battery observation unavailable: {exc}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
