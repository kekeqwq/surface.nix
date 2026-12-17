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
import socket
import subprocess
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime
from itertools import pairwise
from pathlib import Path

readout = runpy.run_path(str(Path(__file__).with_name('denali-suspend-readout.py')))
SYS = Path('/sys')
GAUGES = ('BAT1', 'qcom-battmgr-bat')
INPUTS = ('ADP1', 'qcom-battmgr-ac', 'qcom-battmgr-usb', 'qcom-battmgr-wls')
MODES = ('apss', 'cxsd', 'aosd', 'ddr', 'adsp')
TICKS_PER_S = 19_200_000  # Denali X1E, not a generic Qualcomm timebase
ENTRY, EXIT = 'PM: suspend entry (deep)', 'PM: suspend exit'
POWER_KEY = 'Power key pressed short.'
POWER_KEY_ID = 'b72ea4a2881545a0b50e200e55b9b071'
LOGIND = 'systemd-logind.service'
JOURNAL_SOURCES = ['_TRANSPORT=kernel', 'SYSLOG_FACILITY=0', '+', '_TRANSPORT=journal',
                   '_SYSTEMD_UNIT=' + LOGIND, 'MESSAGE_ID=' + POWER_KEY_ID]
JOURNAL_FIELDS = ('MESSAGE', '_BOOT_ID', '__MONOTONIC_TIMESTAMP', '__REALTIME_TIMESTAMP')
BOOT_KEYS = ('boot_id', 'booted', 'current', 'kernel', 'counters')
REVIEW_KEYS = (*BOOT_KEYS, 'policy')
TOPOLOGY_KEYS = ('usb', 'displays', 'enabled', 'typec', 'attachments', 'ucsi_sinks', 'port1_power_role')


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


# On this board both root ports matter, not just the endpoints. Read the
# driver-core permission, not PCI config space, radio or NVMe status.
PCIE = {'wlan': ('1c08000.pcie', '0004', 'ath12k_wifi7_pci'),
        'nvme': ('1bf8000.pcie', '0006', 'nvme')}


def pcie_wake():
    result = {}
    for role, (host, domain, driver) in PCIE.items():
        port = SYS / 'devices/platform/soc@0' / host / f'pci{domain}:00' / f'{domain}:00:00.0'
        endpoint = port / f'{domain}:01:00.0'
        for name, dev, expected in ((role + '_port', port, 'pcieport'), (role, endpoint, driver)):
            try:
                bound = (dev / 'driver').readlink().name == expected
            except OSError:
                bound = False
            value = read(dev / 'power/wakeup') if bound else None
            result[name] = value if value in ('enabled', 'disabled') else None
    return result


def known_pcie_wake(policy):
    wake = policy.get('pcie_wake')
    return (isinstance(wake, dict) and wake.keys() == {'wlan_port', 'wlan', 'nvme_port', 'nvme'}
            and all(v in ('enabled', 'disabled') for v in wake.values()))


USB_HOSTS = ('a600000.usb', 'a800000.usb')
ONESHOT_WAKE = (*USB_HOSTS, 'gpio-keys')
USB_IDS = {'usb2': ['1d6b', '0002'], 'usb3': ['1d6b', '0003']}
XHCI = re.compile(r'xhci-hcd\.[0-9]+\.auto')
ROOT_HUB = re.compile(r'usb[1-9][0-9]{0,2}')
RUNTIME = ('active', 'suspended', 'resuming', 'suspending', 'error', 'unsupported')


def usb_pm(usb):
    """Read driver-core attributes only on the two bound host chains, never children of a root hub."""
    settings, runtime = {}, {}

    def device(dev, bus, driver):
        if (dev.is_symlink() or not (dev / 'driver').is_symlink()
                or not (dev / 'driver').samefile(SYS / 'bus' / bus / 'drivers' / driver)):
            raise ValueError('unexpected USB driver')
        power = dev / 'power'
        state = read(power / 'runtime_status')
        runtime[dev.name] = state if state in RUNTIME else None
        control = read(power / 'control')
        if driver == 'dwc3-qcom':  # Parent wakeup already lives under policy.wake.
            return control
        return {'node': dev.name, 'control': control, 'wakeup': read(power / 'wakeup')}

    try:
        for host in USB_HOSTS:
            dwc = SYS / 'devices/platform/soc@0' / host
            if not dwc.samefile(SYS / 'bus/platform/devices' / host):
                raise ValueError('unexpected USB parent')
            chain = {'control': device(dwc, 'platform', 'dwc3-qcom')}
            xhci, = (d for d in dwc.iterdir() if XHCI.fullmatch(d.name))
            chain['xhci'] = device(xhci, 'platform', 'xhci-hcd')
            for root in xhci.iterdir():
                if not ROOT_HUB.fullmatch(root.name):
                    continue
                role, = (k for k, ids in USB_IDS.items() if usb.get(root.name) == ids)
                if role in chain or not root.samefile(SYS / 'bus/usb/devices' / root.name):
                    raise ValueError('unexpected USB root')
                chain[role] = device(root, 'usb', 'usb')
            settings[host] = chain
    except (OSError, ValueError):
        return None, None
    return settings, runtime


def known_usb_pm(row):
    policy = row.get('policy', {})
    settings, wake, usb = policy.get('usb_pm'), policy.get('wake'), row.get('usb')
    if (not isinstance(settings, dict) or settings.keys() != set(USB_HOSTS)
            or not isinstance(wake, dict) or wake.keys() != set(ONESHOT_WAKE)
            or any(v not in ('enabled', 'disabled') for v in wake.values()) or not isinstance(usb, dict)):
        return False
    seen = set()
    for chain in settings.values():
        if (not isinstance(chain, dict) or chain.keys() != {'control', 'xhci', 'usb2', 'usb3'}
                or chain['control'] not in ('on', 'auto')):
            return False
        for role in ('xhci', 'usb2', 'usb3'):
            child = chain[role]
            if (not isinstance(child, dict) or child.keys() != {'node', 'control', 'wakeup'}
                    or child['wakeup'] not in ('enabled', 'disabled') or child['control'] not in ('on', 'auto')):
                return False
            node = child['node']
            pattern = XHCI if role == 'xhci' else ROOT_HUB
            if (not isinstance(node, str) or not pattern.fullmatch(node) or node in seen
                    or (role in USB_IDS and usb.get(node) != USB_IDS[role])):
                return False
            seen.add(node)
    return True


# The two external DP controllers, not the internal panel or DRM card numbers.
DP_HOSTS = ('ae90000', 'ae98000')


def dp_pm():
    """Only driver-core files. Never probe the sink or request a modeset."""
    controls, samples = dict.fromkeys(DP_HOSTS), dict.fromkeys(DP_HOSTS)
    for addr in DP_HOSTS:
        dev = SYS / 'devices/platform/soc@0/ae00000.display-subsystem' / f'{addr}.displayport-controller'
        node = SYS / 'firmware/devicetree/base/soc@0/display-subsystem@ae00000' / f'displayport-controller@{addr}'
        try:
            if (dev.is_symlink() or not dev.samefile(SYS / 'bus/platform/devices' / dev.name)
                    or not (dev / 'driver').samefile(SYS / 'bus/platform/drivers/msm-dp-display')
                    or not (dev / 'of_node').samefile(node)
                    or (node / 'compatible').read_bytes() != b'qcom,x1e80100-dp\0'):
                continue
        except OSError:
            continue
        power = dev / 'power'
        control = read(power / 'control')
        controls[addr] = control if control in ('on', 'auto') else None
        stamp = clock()
        state = read(power / 'runtime_status')
        stamp['status'] = state if state in RUNTIME else None
        for key in ('active', 'suspended'):
            value = read(power / f'runtime_{key}_time')
            stamp[key + '_ms'] = int(value) if re.fullmatch(r'[0-9]{1,14}', value or '') else None
        samples[addr] = {**stamp, 'read_s': time.monotonic() - stamp['mono_s']}
    return controls, samples


def known_dp_control(policy):
    controls = policy.get('dp_control')
    return (isinstance(controls, dict) and controls.keys() == set(DP_HOSTS)
            and all(v in ('on', 'auto') for v in controls.values()))


def dp_sample(row, addr):
    data = row.get('dp_runtime')
    return data[addr] if isinstance(data, dict) and isinstance(data.get(addr), dict) else {}


def dp_awake(first, last, addr):
    # rc4 counts non-RPM_SUSPENDED time (including transitions) as active,
    # skips disabled periods, and floors each counter separately to ms.
    if (not first.get('boot_id') or not known_dp_control(first.get('policy', {}))
            or abs((last['boot_s'] - first['boot_s']) - (last['mono_s'] - first['mono_s'])) > 0.01
            or first['policy']['dp_control'] != last.get('policy', {}).get('dp_control')
            or any(first.get(k) != last.get(k) for k in (*BOOT_KEYS, *TOPOLOGY_KEYS))):
        return None
    a, b = (dp_sample(row, addr) for row in (first, last))
    fields = ('active_ms', 'suspended_ms')
    for row, item in ((first, a), (last, b)):
        if (any(type(item.get(k)) not in (int, float) or not 0 <= item[k] < 1e11
                for k in ('mono_s', 'boot_s', 'read_s')) or not timely(row, item)
                or any(type(item.get(k)) is not int or item[k] < 0 for k in fields)
                or sum(item[k] for k in fields) > (item['mono_s'] + item['read_s']) * 1000 + 1):
            return None
    gap = b['mono_s'] - a['mono_s']
    lo, hi = 1000 * (gap - a['read_s']), 1000 * (gap + b['read_s'])
    active, suspended = (b[k] - a[k] for k in fields)
    if (lo <= 0 or abs(b['boot_s'] - a['boot_s'] - gap) > 0.01
            or min(active, suspended) < 0 or active + suspended > hi + 2):
        return None
    return {'elapsed_ms_range': [lo, hi], 'active_delta_ms': active, 'suspended_delta_ms': suspended,
            'status': [s.get('status') if s.get('status') in RUNTIME else None for s in (a, b)]}


def policy():
    # Inspect the actual suspend unit, not just the release suffix or a flake input.
    unit = subprocess.check_output(['systemctl', 'show', 'systemd-suspend.service',
                                    '-p', 'ExecStartPre', '-p', 'Requires'], text=True, timeout=5)
    platform = SYS / 'bus/platform/devices'
    touch = read(SYS / 'bus/spi/devices/spi0.0/behavior_stats') or ''
    return {
        'board': (read(SYS / 'firmware/devicetree/base/compatible') or '').split('\0')[0],
        # A sysfs read can reuse an earlier SAM status, notably right after
        # the driver's resume callback. Not a bound on firmware sample age.
        'bat1_cache_ms': read(SYS / 'module/surface_battery/parameters/cache_time'),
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
        'pcie_wake': pcie_wake(),
        # The required oneshot applies only these permissions just before suspend.
        'wake': {dev: read(platform / dev / 'power/wakeup')
                 for dev in ONESHOT_WAKE},
    }


def snapshot(kind, *, dp2_only=False):
    row = {'kind': kind, 'wall': datetime.now().astimezone().isoformat(), **clock()}
    power = {}
    for name in GAUGES:
        energy, timing = sample(SYS / 'class/power_supply' / name / 'energy_now')
        power[name] = {'energy_now': energy, **timing}
    row['firmware'] = {mode: firmware(mode) for mode in MODES}
    for name in INPUTS:
        power[name] = {'online': read(SYS / 'class/power_supply' / name / 'online')}
    # ucsi_psy_get_online() tests connected + TYPEC_SINK, not source VBUS.
    row['ucsi_sinks'] = {p.name: read(p / 'online')
                         for p in sorted(SYS.glob('class/power_supply/ucsi-source-psy-*'))}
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
    # Runtime status can change even between consecutive reads. It is not
    # a policy setting, a PM callback trace or a measurement during sleep.
    row['policy']['usb_pm'], row['usb_runtime_status'] = usb_pm(row['usb'])
    row['policy']['dp_control'], row['dp_runtime'] = dp_pm()
    if dp2_only:
        row['requested_topology'] = 'dp2-only'
        row['port1_power_role'] = read(SYS / 'class/typec/port1/power_role')
    return row


def topology(row, *, dp2_only=False):
    # Both profiles exclude all non-root USB devices, including storage and FIDO keys.
    hubs = row.get('usb', {})
    if not (len(hubs) == 4 and all(re.fullmatch(r'usb\d+', name) for name in hubs)
            and list(hubs.values()).count(['1d6b', '0002']) == 2
            and list(hubs.values()).count(['1d6b', '0003']) == 2):
        return False
    # Ignore the non-physical writeback connector, not an unexpected second card or output.
    displays = {k: (v, row.get('enabled', {}).get(k)) for k, v in row.get('displays', {}).items()
                if not re.fullmatch(r'card\d+-Writeback-\d+', k)}
    panels = [k for k in displays if re.fullmatch(r'card\d+-eDP-1', k)]
    if len(displays) != 3 or len(panels) != 1:
        return False
    panel, = panels
    prefix = panel.removesuffix('eDP-1')
    off = ('disconnected', 'disabled')
    if (displays[panel] not in (('connected', 'enabled'), ('connected', 'disabled'))
            or displays.get(prefix + 'DP-1') != off):
        return False
    dp2 = displays.get(prefix + 'DP-2')
    if not dp2_only:
        return (dp2 == off and row.get('typec') == {'port0': 'unknown', 'port1': 'unknown'}
                and row.get('attachments') == [] and 'port1_power_role' not in row)
    # The owner identifies the dock and dummy. Do not collect EDIDs or serials.
    return (dp2 == ('connected', 'enabled')
            and any(row.get('typec') == {'port0': 'unknown', 'port1': v} for v in ('normal', 'reverse'))
            and row.get('attachments') == ['port1-partner']
            and row.get('port1_power_role') == '[source] sink')


def bare(row):
    return topology(row)


def battery_errors(row, *, require_ucsi=True):
    power = row['power']
    errors = [name + ':not_offline' for name in INPUTS if power.get(name, {}).get('online') != '0']
    if require_ucsi:
        sinks = row.get('ucsi_sinks', {})
        if len(sinks) != 2 or any(not k.startswith('ucsi-source-psy-') or v != '0' for k, v in sinks.items()):
            errors.append('ucsi_sink_online_or_unknown')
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


def percent_grid(values):
    """Diagnostic only: is a reported mWh value within half a mWh of k% full?"""
    now, full = (int(values[k]) for k in ('energy_now', 'energy_full'))
    if not 0 < now <= full or now % 1000 or full % 1000:
        return None
    level = (100 * now + full // 2) // full
    residual = now * 100 - full * level
    return {'nearest_pct': level, 'residual_uWh': residual / 100,
            'matches': abs(residual) <= 50_000, 'one_pct_uWh': full / 100}


def grid_interval(a, b, seconds):
    # A grid fit neither establishes the true resolution nor corrects the
    # original readings. Use the meter's own window, including awake edges.
    first, last = percent_grid(a), percent_grid(b)
    if not first or not last or not first['matches'] or not last['matches'] or a['energy_full'] != b['energy_full']:
        return None
    return {'before': first, 'after': last, 'steps': first['nearest_pct'] - last['nearest_pct'],
            'one_step_equivalent_W': first['one_pct_uWh'] * 0.0036 / seconds}


def counter_fields(row, mode):
    return (row.get('firmware', {}).get(mode) or {}).get('fields', {})


def valid_counter(fields):
    # struct sleep_stats: u32 count, u64 timestamps and accumulated ticks.
    widths = {'Count': 32, 'Last Entered At': 64, 'Last Exited At': 64, 'Accumulated Duration': 64}
    return (isinstance(fields, dict) and fields.keys() == widths.keys()
            and all(type(fields[k]) is int and 0 <= fields[k] < (1 << bits) for k, bits in widths.items()))


def timely(row, stamp):
    try:
        offset = stamp['boot_s'] - row['boot_s']
        elapsed_mono = stamp['mono_s'] - row['mono_s']
        return (0 <= offset <= 2 and 0 <= stamp['read_s'] <= 1 and elapsed_mono >= 0
                and abs(elapsed_mono - offset) <= 0.01)
    except (KeyError, TypeError):
        return False


def preflight(row, *, dp2_only=False):
    errors = battery_errors(row)
    for name in GAUGES:
        if not timely(row, row['power'].get(name)):
            errors.append(name + ':mistimed')
    if not errors:
        sam = row['power']['BAT1']
        if not 75 <= int(sam['capacity']) <= 90 or int(sam['energy_now']) < 36_000_000:
            errors.append('BAT1:outside_screen_range')
        if separated(row):
            errors.append('meter_gap_over_2pct')
    if not topology(row, dp2_only=dp2_only):
        errors.append('not_dp2_only_or_incomplete_inventory' if dp2_only else 'not_bare_or_incomplete_inventory')
    if row.get('requested_topology', 'bare') != ('dp2-only' if dp2_only else 'bare'):
        errors.append('unexpected_topology_request')
    if (not row.get('boot_id') or not row['kernel'].endswith('-Surface')
            or row['current'] != row['booted'] or not row['current'].startswith('/nix/store/')
            or row['mem_sleep'] != 's2idle [deep]' or '[none]' not in (row['pm_test'] or '').split()
            or any(not (row['counters'].get(k) or '').isdigit() for k in ('success', 'fail'))):
        errors.append('daily_boot_or_pm_state')
    required = {'board': 'microsoft,denali-oled', 'acwake': 'Y', 'gmu': 'adreno_gmu', 'gcc': '1',
                'gpucc': '1', 'touch_sleep': 'off', 'touch_ready': True, 'wsa_wait': True,
                'key_policy': True, 'pmic_key': 'enabled'}
    errors.extend('policy:' + k for k, v in required.items() if row.get('policy', {}).get(k) != v)
    # Older generic receipts predate these fields. Do not invent them.
    if 'pcie_wake' in row.get('policy', {}) and not known_pcie_wake(row['policy']):
        errors.append('policy:pcie_wake')
    if 'usb_pm' in row.get('policy', {}) and not known_usb_pm(row):
        errors.append('policy:usb_pm')
    if 'dp_control' in row.get('policy', {}) and not known_dp_control(row['policy']):
        errors.append('policy:dp_control')
    for mode in MODES:
        if not valid_counter(counter_fields(row, mode)) or not timely(row, row['firmware'][mode]):
            errors.append('firmware:' + mode)
    return errors


def elapsed(first, last):
    dt = last['boot_s'] - first['boot_s']
    awake = last['mono_s'] - first['mono_s']
    if not math.isfinite(dt) or not math.isfinite(awake) or dt <= 0 or awake < 0 or awake > dt + 0.01:
        raise ValueError('invalid boottime/monotonic interval')
    return dt, awake, dt - awake


def stability(earlier, before, *, dp2_only=False):
    errors = preflight(earlier, dp2_only=dp2_only) + preflight(before, dp2_only=dp2_only)
    if errors:
        return sorted(set(errors))
    dt, _, suspended = elapsed(earlier, before)
    stable_keys = REVIEW_KEYS + TOPOLOGY_KEYS
    if not 55 <= dt <= 75 or abs(suspended) > 0.01 or any(earlier.get(k) != before.get(k) for k in stable_keys):
        errors.append('not_one_stable_awake_minute')
    for mode in MODES:
        # Identical counters during an awake minute are normal. Do not admit
        # resets or stale edges as a fresh baseline. Open ADSP counters have
        # live adjustments; do not treat those as closed residency.
        old, new = (counter_fields(r, mode) for r in (earlier, before))
        pair = counter_pair(mode, old, new)
        if (new['Count'] < old['Count'] or new['Last Entered At'] < old['Last Entered At']
                or new['Last Exited At'] < old['Last Exited At']
                or (mode == 'apss' and new['Last Entered At'] > new['Last Exited At'])
                or (not pair.get('open_interval_at_sample') and pair['status'] not in ('advanced', 'unchanged'))):
            errors.append('unstable_counter:' + mode)
    for name in GAUGES:
        a, b = (row['power'][name] for row in (earlier, before))
        drop = int(a['energy_now']) - int(b['energy_now'])
        if a['energy_full'] != b['energy_full'] or not 0 <= drop <= 500_000:
            errors.append(name + ':unstable_start')
        elif name == 'BAT1' and drop == 0:
            # SAM held an exact 80% through an earlier awake discharge.
            # Do not require the much coarser PMIC meter to step in a minute.
            errors.append('BAT1:no_awake_decrement')
    return errors


def sample_seconds(before, after, a, b, pm_entry):
    if not timely(before, a) or not timely(after, b):
        raise ValueError('stale, slow or mistimed sample')
    if a['mono_s'] + a['read_s'] > pm_entry:
        raise ValueError('reads do not bracket the PM cycle')
    return elapsed(a, b)[0]


def counter_pair(mode, old, new):
    def capture(fields):
        return {'counters': {('qcom_stats', mode): fields} if fields else {}}

    if any(fields and not valid_counter(fields) for fields in (old, new)):
        return {'status': 'malformed_counter'}
    entry = readout['probe_mode'](capture(old), capture(new), mode)
    if entry['status'] != 'advanced' or entry.get('open_interval_at_sample'):
        return entry
    old_exit = old['Last Exited At']
    entered, exited = new['Last Entered At'], new['Last Exited At']
    # The newest closed interval is included once. Any other new intervals
    # must fit between the previous exit and the newest entry, without overlap.
    other = entry['duration_ticks_delta'] - (exited - entered)
    if entered < old_exit or entered <= old['Last Entered At'] or exited <= old_exit:
        entry['status'] = 'stale_or_reset_edges'
    elif not 0 <= other <= entered - old_exit or (entry['count_delta'] == 1 and other):
        entry['status'] = 'inconsistent_closed_duration'
    return entry


def paired_counters(before, after, pm_entry):
    result = {}
    for mode in MODES:
        entry = counter_pair(mode, counter_fields(before, mode), counter_fields(after, mode))
        result[mode] = entry
        if entry.get('open_interval_at_sample') or entry['status'] not in ('advanced', 'unchanged'):
            continue
        a, b = (row['firmware'][mode] for row in (before, after))
        dt = sample_seconds(before, after, a, b, pm_entry)
        seconds = entry['duration_ticks_delta'] / TICKS_PER_S
        entry.update(sample_s=dt, duration_s=seconds)
        if seconds <= dt:
            entry['sample_fraction'] = seconds / dt
            if entry['count_delta']:
                entry['mean_completed_ms'] = 1000 * seconds / entry['count_delta']
        else:
            entry['status'] = 'duration_exceeds_sample'
    return result


def apss_alignment(item, sleep):
    # APSS may have also idled at the awake edges: its Count delta is not
    # the number of Linux suspend cycles. Keep both durations independent.
    if item['status'] != 'advanced' or 'sample_fraction' not in item:
        return None
    fields = item['after']
    last = (fields['Last Exited At'] - fields['Last Entered At']) / TICKS_PER_S
    return {'last_closed_s': last, 'last_minus_os_sleep_s': last - sleep,
            'accumulated_minus_os_sleep_s': item['duration_s'] - sleep}


def last_overlap(apss, fields):
    # Only the two *last* closed intervals in the shared 19.2 MHz timebase.
    # A later edge can overwrite the one at resume, particularly for ADSP.
    start, end = apss['Last Entered At'], apss['Last Exited At']
    entered, exited = fields['Last Entered At'], fields['Last Exited At']
    if start >= end or entered >= exited:
        return None
    overlap = max(0, min(end, exited) - max(start, entered))
    return {'entry_minus_apss_exit_ms': (entered - end) * 1000 / TICKS_PER_S,
            'exit_minus_apss_exit_ms': (exited - end) * 1000 / TICKS_PER_S,
            'last_overlap_ms': overlap * 1000 / TICKS_PER_S}


def add_sleep_bounds(counters, before, after, sleep):
    for mode, item in counters.items():
        if 'sample_fraction' not in item:
            continue
        # MONOTONIC stops during sleep. The gap from start of the first
        # read to end of the second bounds all awake time between samples,
        # including the unknown instant each driver obtained its value.
        a, b = (r['firmware'][mode] for r in (before, after))
        awake_max = b['mono_s'] + b['read_s'] - a['mono_s']
        seconds = item['duration_s']
        lower, upper = max(0, seconds - awake_max), min(sleep, seconds)
        if lower > upper:
            raise ValueError(f'{mode}: firmware duration exceeds sleep plus awake edges')
        item['sleep_overlap_s'] = {'awake_limit': awake_max, 'min': lower, 'max': upper}
        if mode != 'apss' and item['status'] == 'advanced':
            item['last_vs_apss'] = last_overlap(counters['apss']['after'], item['after'])


def replay(rows):
    # Also accept the initial Gen 52 JSONL. Do not fill its missing evidence
    # with a later debugfs dump, infer the IRQ name, or pretend it was bare.
    stable = rows[0] if rows and rows[0].get('kind') == 'settling' else None
    if stable:
        rows = rows[1:]
    # A logind power-key row may precede the entry edge; split the operator
    # press delay from the system-side suspend transition. Older receipts
    # (e.g. the Gen 52 JSONL) have no such row and remain accepted.
    press = None
    if len(rows) > 1 and rows[1].get('kind') == 'power-key':
        press = rows[1]
        rows = [rows[0], *rows[2:]]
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
    if press is not None and (
            press['MESSAGE'] != POWER_KEY or press['_BOOT_ID'] != before['boot_id'].replace('-', '')
            or not before['mono_s'] <= int(press['__MONOTONIC_TIMESTAMP']) / 1e6 < first):
        raise ValueError('power key press outside the suspend window or wrong boot')
    dt, awake, sleep = elapsed(before, after)
    if sleep <= 0 or not before['mono_s'] <= first < last <= after['mono_s']:
        raise ValueError('invalid sleep or journal timestamps outside samples')
    profile = before.get('requested_topology', 'bare')
    dp2_only = profile == 'dp2-only'
    if (profile not in ('bare', 'dp2-only') or (dp2_only and not stable)
            or any(r.get('requested_topology', 'bare') != profile for r in (stable, after, *later) if r)):
        raise ValueError('unknown, mixed or unpaired topology request')
    flags = stability(stable, before, dp2_only=dp2_only) if stable else ['no_settling_pair']
    if dp2_only:
        if not all(topology(r, dp2_only=True) for r in (before, after)):
            flags.append('not_verified_dp2_only')
    elif not bare(before) or not bare(after):
        flags.append('not_verified_bare')
    require_ucsi = bool(stable) or any('ucsi_sinks' in r for r in (before, after, *later))
    if not require_ucsi:
        flags.append('no_ucsi_input_evidence')
    for key in TOPOLOGY_KEYS:
        if after.get(key) != before.get(key):
            flags.append(key + ':changed')
    policy_before = before.get('policy', {})
    for field in ('pcie_wake', 'usb_pm', 'dp_control'):
        if field in policy_before:
            for row in (after, *later):
                if row.get('policy', {}).get(field) != policy_before[field]:
                    flags.append(f"{row['kind']}:{field}_changed_or_missing")
    if after.get('irq_actions') != 'pmic_pwrkey' or not (after.get('last_wake_irq') or '').isdigit():
        flags.append('power_key_not_verified')
    if after.get('policy', {}).get('wake') != dict.fromkeys(ONESHOT_WAKE, 'disabled'):
        flags.append('wake_permissions_unverified')
    if after['mono_s'] - last > 1 or first - before['mono_s'] > 30:
        flags.append('long_awake_boundary')
    counters = paired_counters(before, after, first)
    flags.extend('unpaired:' + mode for mode, item in counters.items() if 'sample_fraction' not in item)
    alignment = apss_alignment(counters['apss'], sleep)
    if alignment is None:
        flags.append('no_apss_cross_check')
    elif abs(alignment['last_minus_os_sleep_s']) > 1 or alignment['accumulated_minus_os_sleep_s'] < -1:
        # Diagnostic tolerance, not a reason to replace the OS sleep time.
        flags.append('apss_sleep_mismatch')
    else:
        add_sleep_bounds(counters, before, after, sleep)
    report = {'sample_s': dt, 'os_sleep_s': sleep, 'awake_s': awake, 'apss_alignment': alignment,
              'before_to_entry_s': first - before['mono_s'], 'exit_to_first_s': after['mono_s'] - last,
              'wake_irq': after.get('last_wake_irq'), 'irq_actions': after.get('irq_actions'),
              'firmware': counters, 'flags': flags, 'gauges': {}, 'follow_up': []}
    if known_pcie_wake(policy_before):
        report['pcie_wake_before'] = policy_before['pcie_wake']
    if known_dp_control(policy_before):
        report['dp_control_before'] = policy_before['dp_control']
        report['dp_awake'] = {}
        for row in (stable, before, after, *later):
            if row and any(dp_sample(row, addr).get('status') == 'error' for addr in DP_HOSTS):
                flags.append(row['kind'] + ':dp_runtime_error')
        # Never take a delta through system suspend. Compare consecutive
        # snapshots of the settling minute and of the follow-up separately.
        for a, b in [(stable, before), *pairwise([after, *later])]:
            if a:
                report['dp_awake'][a['kind'] + '_to_' + b['kind']] = {
                    addr: dp_awake(a, b, addr) for addr in DP_HOSTS}
    if known_usb_pm(before):
        settings = policy_before['usb_pm']
        report['usb_pm_before'] = settings
        nodes = {*settings, *(c[k]['node'] for c in settings.values() for k in ('xhci', 'usb2', 'usb3'))}
        report['usb_runtime_status'] = {}
        for row in (stable, before, after, *later):
            if row:
                states = row.get('usb_runtime_status')
                if (not isinstance(states, dict) or states.keys() != nodes
                        or any(v is not None and v not in RUNTIME for v in states.values())):
                    states = None
                report['usb_runtime_status'][row['kind']] = states
                if states and 'error' in states.values():
                    flags.append(row['kind'] + ':usb_runtime_error')
    if press is not None:
        press_s = int(press['__MONOTONIC_TIMESTAMP']) / 1e6
        report['before_to_press_s'] = press_s - before['mono_s']
        report['press_to_entry_s'] = first - press_s
        if abs(report['before_to_press_s']) > 60:
            flags.append('power_key_operator_delay_over_60s')
        if not 5 <= report['press_to_entry_s'] <= 15:
            flags.append('press_to_entry_unexpected')
    if dp2_only:
        report['requested_topology'] = profile
    errors = [r['kind'] + ':' + e for r in (before, after) for e in battery_errors(r, require_ucsi=require_ucsi)]
    flags.extend(errors)
    if not errors:
        report['pmic_minus_sam_uWh'] = [gap(r) for r in (before, after)]
        for r in (before, after):
            if separated(r):
                flags.append(r['kind'] + ':meter_gap_over_2pct')
        for name in GAUGES:
            a, b = [r['power'][name] for r in (before, after)]
            drop = int(a['energy_now']) - int(b['energy_now'])
            # The old receipt timestamps the whole snapshot, not each meter.
            seconds = sample_seconds(before, after, a, b, first) if stable or 'boot_s' in a or 'boot_s' in b else dt
            data = report['gauges'][name] = {'drop_uWh': drop, 'sample_s': seconds}
            if grid := grid_interval(a, b, seconds):
                data['percent_grid_fit'] = grid
                if 0 <= grid['steps'] <= 1:
                    flags.append(name + ':at_most_one_grid_step')
            if a['energy_full'] != b['energy_full'] or drop <= 0 or max(int(v['capacity']) for v in (a, b)) >= 99:
                flags.append(name + ':changed_full_plateau_or_no_drop')
                continue
            data['interval_mean_W'] = drop * 0.0036 / seconds
    for r, target in zip(later, (30, 60)):
        seconds, _, additional_sleep = elapsed(after, r)
        if (any(r[k] != after[k] for k in BOOT_KEYS)
                or abs(seconds - target) > 5 or abs(additional_sleep) > 0.01):
            raise ValueError('follow-up includes another sleep, wrong timing or changed boot')
        errors = battery_errors(r, require_ucsi=require_ucsi)
        for name in GAUGES:
            if stable and not timely(r, r['power'].get(name)):
                errors.append(name + ':mistimed')
            if r['power'].get(name, {}).get('energy_full') != after['power'].get(name, {}).get('energy_full'):
                errors.append(name + ':full_reference_changed')
        if any(after.get(k) != r.get(k) for k in TOPOLOGY_KEYS):
            errors.append('topology_changed')
        if r.get('policy') and not r['policy'].get('touch_ready'):
            errors.append('touch_not_ready')
        flags.extend(r['kind'] + ':' + e for e in errors)
        report['follow_up'].append({'after_s': seconds, 'errors': errors,
                                    'energy_uWh': {k: r['power'].get(k, {}).get('energy_now') for k in GAUGES}})
    if len(later) != 2:
        flags.append('incomplete_follow_up')
    return report


def journal_cursor():
    # A record written to /dev/kmsg by userspace is not a LOG_KERN PM edge.
    journal = ['journalctl', '-b', '0', '--no-pager', '-n', '1', '-o', 'json',
               '--output-fields=_BOOT_ID', *JOURNAL_SOURCES]
    return json.loads(subprocess.check_output(journal, timeout=5))['__CURSOR']


def journal_command(cursor):
    # -k would silently filter out every logind press despite the regexp.
    # Keep boot, transport and sender restrictions as well as the message
    # match. The wake press can arrive *before* the kernel exit message.
    return ['journalctl', '-b', '0', '--no-pager', '--after-cursor=' + cursor,
            '--follow', '--lines=all', '--synchronize-on-exit=no', '-o', 'json',
            '--output-fields=MESSAGE,_TRANSPORT,SYSLOG_FACILITY,_SYSTEMD_UNIT,MESSAGE_ID',
            r'--grep=^(?:PM: suspend (?:entry \([^)]+\)|exit)|Power key pressed short\.)$',
            *JOURNAL_SOURCES]


def wait_for_journal(notifier, follower):
    # systemd 262 journalctl sends READY=1 only after processing initial
    # entries. Reject an early edge, EOF or startup failure before prompting.
    with selectors.DefaultSelector() as selector:
        selector.register(notifier, selectors.EVENT_READ)
        selector.register(follower.stdout, selectors.EVENT_READ)
        ready = selector.select(3)
        if (len(ready) != 1 or ready[0][0].fileobj is not notifier
                or b'READY=1' not in notifier.recv(1024).splitlines()
                or follower.poll() is not None or selector.select(0)):
            raise ValueError('journal not ready or event before prompt; do not press the power key')


@contextmanager
def journal_follower(cursor):
    with tempfile.TemporaryDirectory() as tmp, socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as notifier:
        address = str(Path(tmp) / 'notify')
        notifier.bind(address)
        with subprocess.Popen(journal_command(cursor), env={**os.environ, 'NOTIFY_SOCKET': address},
                              stdout=subprocess.PIPE, bufsize=0) as follower:
            try:
                wait_for_journal(notifier, follower)
                yield follower.stdout
            finally:
                follower.terminate()


def events(stream, deadline):
    # CLOCK_MONOTONIC stops during suspend. No wakeup alarm and no sampling
    # loop. Avoid text buffering past a PM exit returned in the same read.
    with selectors.DefaultSelector() as selector:
        selector.register(stream, selectors.EVENT_READ)
        pending = b''
        while (remaining := deadline - time.monotonic()) > 0 and selector.select(remaining):
            chunk = os.read(stream.fileno(), 65536)
            if not chunk:
                raise ValueError('journal ended with no complete deep cycle')
            pending += chunk
            while b'\n' in pending:
                line, pending = pending.split(b'\n', 1)
                event = json.loads(line)
                if event['MESSAGE'] == POWER_KEY:
                    if (event.get('_TRANSPORT') != 'journal' or event.get('_SYSTEMD_UNIT') != LOGIND
                            or event.get('MESSAGE_ID') != POWER_KEY_ID):
                        raise ValueError('unexpected power key event source')
                elif event.get('_TRANSPORT') != 'kernel' or event.get('SYSLOG_FACILITY') != '0':
                    raise ValueError('unexpected PM event source')
                yield {k: event[k] for k in JOURNAL_FIELDS}
    raise ValueError('no complete deep cycle within 90 awake seconds')


def next_edge(messages, expected):
    for event in messages:
        if event['MESSAGE'] == expected:
            return event
        if expected != EXIT or event['MESSAGE'] != POWER_KEY:
            raise ValueError('unexpected or duplicate event in deep cycle')
        # A wake press before EXIT must not be counted as the initiating press.
    raise ValueError('journal ended before the expected PM edge')


def review_baseline(row, *, dp2_only=False):
    # The attended DP-2 observation starts with the lid open. Bind the
    # requested profile and actual route (including orientation) to its code.
    # Keep legacy bare reviews, which can be made before undocking, unchanged.
    keys = REVIEW_KEYS
    if dp2_only:
        if (row.get('requested_topology') != 'dp2-only' or not topology(row, dp2_only=True)
                or not any(re.fullmatch(r'card\d+-eDP-1', k) and row['enabled'][k] == 'enabled'
                           for k in row['displays'])):
            raise ValueError('need eDP-1 and upper-port DP-2 active, source role and only USB roots')
        keys += ('requested_topology', *TOPOLOGY_KEYS)
    return {k: row[k] for k in keys}


def observe(out, *, dp2_only=False, review=None):
    rows = []

    def emit(row):
        rows.append(row)
        print(json.dumps(row), file=out, flush=True)
        os.fsync(out.fileno())

    earlier = snapshot('settling', dp2_only=dp2_only)
    if review is not None:
        # Bind optional run-specific provenance to the actual first sample.
        # Never substitute an earlier operator review for either preflight.
        if review['baseline'] != review_baseline(earlier, dp2_only=dp2_only):
            raise ValueError('reviewed baseline changed before settling')
        earlier['review'] = review
    emit(earlier)
    if errors := preflight(earlier, dp2_only=dp2_only):
        raise ValueError(', '.join(errors))
    print('Leave the unplugged Surface awake and untouched for one minute.', flush=True)
    time.sleep(50)
    print('10 seconds until the final check. Stay by the power key; do not press yet.', flush=True)
    time.sleep(10)
    cursor = journal_cursor()
    before = snapshot('before', dp2_only=dp2_only)
    emit(before)
    if errors := stability(earlier, before, dp2_only=dp2_only):
        raise ValueError(', '.join(errors))
    with journal_follower(cursor) as stream:
        ready = clock()
        age = ready['boot_s'] - before['boot_s']
        if not (0 <= age <= 5 and abs(ready['mono_s'] - before['mono_s'] - age) <= 0.01):
            raise ValueError('stale pre-suspend snapshot; do not press the power key')
        print('Ready: briefly press the power key now (within 10 s). Observer never requests sleep.', flush=True)
        messages = events(stream, time.monotonic() + 90)
        event = next(messages, None)
        if event is None:
            raise ValueError('journal ended before deep entry')
        if event['MESSAGE'] == POWER_KEY:
            emit({**event, 'kind': 'power-key'})
            event = next_edge(messages, ENTRY)
        if event['MESSAGE'] != ENTRY:
            raise ValueError('unexpected first PM edge')
        emit(event)
        exit_ = next_edge(messages, EXIT)
        emit(exit_)
        for row in (event, exit_):
            if row['_BOOT_ID'] != before['boot_id'].replace('-', ''):
                raise ValueError('unexpected PM edge or boot')
        emit(snapshot('first-resume', dp2_only=dp2_only))
        if rows[-1]['counters'] == before['counters']:
            raise ValueError('suspend counters did not advance')
    wake = rows[-1]['mono_s']
    for seconds in (30, 60):
        time.sleep(max(0, wake + seconds - time.monotonic()))
        emit(snapshot(f'resume-plus-{seconds}s', dp2_only=dp2_only))
    return replay(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--replay', type=Path, metavar='JSONL', help='offline, no hardware or journal access')
    mode.add_argument('--observe', type=Path, metavar='NEW_JSONL', help='attended only; wait for manual power key')
    parser.add_argument('--dp2-only', action='store_true',
                        help='attended comparison: upper port DP-2 active, no USB peripherals or external power')
    args = parser.parse_args()
    if args.replay and args.dp2_only:
        parser.error('replay reads the requested topology from the receipt')
    try:
        if args.replay:
            report = replay([json.loads(line) for line in args.replay.read_text().splitlines()])
        elif args.observe:
            if os.geteuid() != 0:
                parser.error('root access is required for the paired debugfs and kernel journal reads')
            with os.fdopen(os.open(args.observe, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'w') as out:
                report = observe(out, dp2_only=args.dp2_only)
        else:
            row = snapshot('check', dp2_only=args.dp2_only)
            errors = preflight(row, dp2_only=args.dp2_only)
            print(json.dumps({'sample': row, 'errors': errors}, indent=2))
            return 1 if errors else 0
        print(json.dumps(report, indent=2, allow_nan=False))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError) as exc:
        parser.exit(2, f'Battery observation unavailable: {exc}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
