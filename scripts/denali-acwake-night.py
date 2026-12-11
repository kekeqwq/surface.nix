#!/usr/bin/env python3
"""Read-only ACWake overnight observer; no wake timers or input-event capture."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import time

SYS = Path('/sys')
TOUCH = SYS / 'bus/spi/devices/spi0.0/behavior_stats'
BOOT = Path('/proc/sys/kernel/random/boot_id')
EVENTS = (r'PM: suspend (entry|exit)|Denali deep comparison|notifications lost|'
          r'\bLid (opened|closed)\b|mshw0485-touch.*(dispatching|initialized|failed|reset notification)')


def read(path):
    try:
        return path.read_text().strip()
    except OSError as exc:
        return {'errno': exc.errno}


def snapshot(label, battery=False):
    # Sample energy first, before inspecting touch or display after a wake.
    meter = take_battery_readings() if battery else None
    irq = read(SYS / 'power/pm_wakeup_irq')
    line = None
    if isinstance(irq, str) and irq.isdigit():
        line = next((ln.strip() for ln in Path('/proc/interrupts').read_text().splitlines()
                     if re.match(rf'^\s*{irq}:', ln)), None)
    return {
        'kind': label, 'wall_ns': time.time_ns(), 'boot_id': read(BOOT),
        'mono_ns': time.monotonic_ns(), 'boot_ns': time.clock_gettime_ns(time.CLOCK_BOOTTIME),
        'success': read(SYS / 'power/suspend_stats/success'),
        'fail': read(SYS / 'power/suspend_stats/fail'),
        'mem_sleep': read(SYS / 'power/mem_sleep'),
        'ac': {name: read(SYS / f'class/power_supply/{name}/online')
               for name in ('ADP1', 'qcom-battmgr-ac')},
        'dp': {f.parent.name: read(f) for f in SYS.glob('class/drm/card*-DP-*/status')},
        'edp': {f.parent.name: read(f) for f in SYS.glob('class/drm/card*-eDP-*/enabled')},
        'edp_status': {f.parent.name: read(f) for f in SYS.glob('class/drm/card*-eDP-*/status')},
        'usb': usb_ids(),
        'pm_wakeup_irq': irq, 'irq_line': line, 'touch': read(TOUCH),
        **({'battery': meter} if battery else {}),
    }


def take_battery_readings():
    root = SYS / 'class/power_supply'
    fields = ('capacity', 'status', 'energy_now', 'energy_full', 'power_now')
    return {'wall_ns': time.time_ns(), 'mono_ns': time.monotonic_ns(),
            **{name: {field: read(root / name / field) for field in fields}
               for name in ('BAT1', 'qcom-battmgr-bat')}}


def battery_ready(record):
    sam = record['battery']['BAT1']
    pmic = record['battery']['qcom-battmgr-bat']
    if set(record['ac'].values()) != {'0'} or sam['status'] != 'Discharging' or pmic['status'] != 'Discharging':
        return False
    try:
        capacity, energy, full = (int(sam[name]) for name in ('capacity', 'energy_now', 'energy_full'))
    except (TypeError, ValueError):
        return False
    # Admission floor, not a guarantee that an uncharacterized drain leaves reserve.
    return 75 <= capacity <= 100 and 36_000_000 <= energy <= full


def usb_ids():
    return {p.name: (read(p / 'idVendor'), read(p / 'idProduct'))
            for p in sorted(SYS.glob('bus/usb/devices/*')) if (p / 'idVendor').exists()}


def screen_topology_ready(record):
    usb = record['usb']
    return (bool(record['dp']) and set(record['dp'].values()) == {'disconnected'}
            and 'connected' in record['edp_status'].values() and bool(usb)
            and all(re.fullmatch(r'usb\d+', path) and v == '1d6b' for path, (v, _) in usb.items()))


def emit(record):
    print(json.dumps(record), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--follow', action='store_true', help='start a passive current-boot journal follower')
    parser.add_argument('--battery', action='store_true', help='record both meters; follow requires a charged, unplugged battery')
    parser.add_argument('--battery-screen', action='store_true',
                        help='one dock-off battery cycle, then two awake follow-up samples')
    args = parser.parse_args()
    if args.battery_screen and not (args.follow and args.battery):
        parser.error('--battery-screen requires --follow --battery')
    if not args.follow:
        emit(snapshot('manual', args.battery))
        return
    start = time.time_ns()
    before = snapshot('before', args.battery)
    supply_ready = battery_ready(before) if args.battery else set(before['ac'].values()) == {'1'}
    if args.battery_screen and (not supply_ready or not screen_topology_ready(before)
                                or int(before['battery']['BAT1']['capacity']) > 90):
        print(json.dumps({k: before[k] for k in ('ac', 'dp', 'edp', 'edp_status', 'usb', 'battery')}),
              file=sys.stderr)
        raise SystemExit('screen requires dock-off connected eDP, USB root hubs only, both AC offline, BAT1 75–90% and ≥36 Wh')
    if (not Path('/proc/sys/kernel/osrelease').read_text().strip().endswith('-Surface-ACWake')
            or read(SYS / 'module/qcom_glink_smem/parameters/denali_deep_ac_wake_compare') != 'Y'
            or before['mem_sleep'] != 's2idle [deep]'
            or '[none]' not in str(read(SYS / 'power/pm_test'))
            or not supply_ready
            or not isinstance(before['touch'], str)
            or 'mode_enabled=1' not in before['touch'].splitlines()):
        raise SystemExit('ACWake, deep, correct supply/charge state and working touch are required')
    cmd = ['journalctl', '-b', '0', '--no-pager', '--since', f'@{start // 10**9}',
           '--follow', '--lines=all', '-o', 'json', '--grep', EVENTS, '_TRANSPORT=kernel', '+', '_SYSTEMD_UNIT=systemd-logind.service']
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True) as follower:
        try:
            emit(before)
            entered = False
            for line in follower.stdout:
                row = json.loads(line)
                if int(row['__REALTIME_TIMESTAMP']) * 1000 < start:
                    continue
                if row.get('_BOOT_ID') != before['boot_id'].replace('-', ''):
                    raise SystemExit('unexpected journal boot ID')
                msg = row['MESSAGE']
                emit({'kind': 'journal', 'message': msg, 'boot_id': row['_BOOT_ID'],
                      'wall_us': row['__REALTIME_TIMESTAMP'], 'mono_us': row['__MONOTONIC_TIMESTAMP']})
                if 'PM: suspend entry (deep)' in msg:
                    entered = True
                if 'PM: suspend exit' in msg:
                    emit(snapshot('resume', args.battery))
                    if args.battery_screen and entered:
                        # These follow-ups run only after wake; no wake alarm.
                        for seconds in (30, 60):
                            time.sleep(30)
                            emit(snapshot(f'after-{seconds}s', True))
                        return
                elif 'Lid opened' in msg:
                    emit(snapshot('lid-open', args.battery))
                elif 'mshw0485-touch' in msg and ('initialized' in msg or 'failed' in msg):
                    emit(snapshot('touch-result', args.battery))
            raise SystemExit(f'journal follower stopped ({follower.wait()})')
        finally:
            if follower.poll() is None:
                follower.terminate()


if __name__ == '__main__':
    main()
