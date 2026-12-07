#!/usr/bin/env python3
"""Read-only ACWake overnight observer; no wake timers or input-event capture."""
import argparse
import json
from pathlib import Path
import re
import subprocess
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


def snapshot(label):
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
        'pm_wakeup_irq': irq, 'irq_line': line, 'touch': read(TOUCH),
    }


def emit(record):
    print(json.dumps(record), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--follow', action='store_true', help='start a passive current-boot journal follower')
    args = parser.parse_args()
    if not args.follow:
        emit(snapshot('manual'))
        return
    start = time.time_ns()
    before = snapshot('before')
    if (not Path('/proc/sys/kernel/osrelease').read_text().strip().endswith('-Surface-ACWake')
            or read(SYS / 'module/qcom_glink_smem/parameters/denali_deep_ac_wake_compare') != 'Y'
            or before['mem_sleep'] != 's2idle [deep]'
            or '[none]' not in str(read(SYS / 'power/pm_test'))
            or set(before['ac'].values()) != {'1'}
            or not isinstance(before['touch'], str)
            or 'mode_enabled=1' not in before['touch'].splitlines()):
        raise SystemExit('ACWake, deep, both AC supplies and working touch are required')
    cmd = ['journalctl', '-b', '0', '--no-pager', '--since', f'@{start // 10**9}',
           '--follow', '--lines=all', '-o', 'json', '--grep', EVENTS, '_TRANSPORT=kernel', '+', '_SYSTEMD_UNIT=systemd-logind.service']
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True) as follower:
        try:
            emit(before)
            for line in follower.stdout:
                row = json.loads(line)
                if int(row['__REALTIME_TIMESTAMP']) * 1000 < start:
                    continue
                if row.get('_BOOT_ID') != before['boot_id'].replace('-', ''):
                    raise SystemExit('unexpected journal boot ID')
                msg = row['MESSAGE']
                emit({'kind': 'journal', 'message': msg, 'boot_id': row['_BOOT_ID'],
                      'wall_us': row['__REALTIME_TIMESTAMP'], 'mono_us': row['__MONOTONIC_TIMESTAMP']})
                if 'PM: suspend exit' in msg:
                    emit(snapshot('resume'))
                elif 'Lid opened' in msg:
                    emit(snapshot('lid-open'))
                elif 'mshw0485-touch' in msg and ('initialized' in msg or 'failed' in msg):
                    emit(snapshot('touch-result'))
            raise SystemExit(f'journal follower stopped ({follower.wait()})')
        finally:
            if follower.poll() is None:
                follower.terminate()


if __name__ == '__main__':
    main()
