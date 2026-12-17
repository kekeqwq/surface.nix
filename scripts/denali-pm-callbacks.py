"""Offline only: compare completed phases in saved Denali wake-display traces.

Read the original baseline, events and trace.log, not tracefs or a journal.
Offsets are in the trace's boot clock relative to the start of each phase.
The archived streams can end inside dpm_complete; never analyze that tail.
"""

import argparse
import hashlib
import json
import os
import re
import stat
from datetime import datetime
from pathlib import Path
from uuid import UUID

EVENTS = ('suspend_resume', 'wakeup_source_activate', 'device_pm_callback_start', 'device_pm_callback_end')
LINE = re.compile(r'.{1,16}-([0-9]+)\s+\[[0-9]+\]\s+\S+\s+([0-9]+)\.([0-9]{6}): (\w+): (.+)')
PHASES = ('dpm_prepare', 'dpm_suspend', 'dpm_suspend_late', 'dpm_suspend_noirq', 'machine_suspend',
          'dpm_resume_noirq', 'dpm_resume_early', 'dpm_resume')
# Match trace_device_pm_callback_start(driver, device, parent, info, event),
# not a substring in a process name or a coincidentally similar child device.
DEVICES = {
    'soc': ('simple-pm-bus soc@0', 'platform'),
    'gcc': ('gcc-x1e80100 100000.clock-controller', 'soc@0'),
    'reg_dummy': ('regulator regulator.0', 'reg-dummy'),
    'icc_1': ('qnoc-x1e80100 interconnect-1', 'platform'),
    'icc_150': ('qnoc-x1e80100 1500000.interconnect', 'soc@0'),
    'icc_174': ('qnoc-x1e80100 1740000.interconnect', 'soc@0'),
    'icc_264': ('qnoc-x1e80100 26400000.interconnect', 'soc@0'),
    'nvme_host': ('qcom-pcie 1bf8000.pcie', 'soc@0'),
    'wlan_host': ('qcom-pcie 1c08000.pcie', 'soc@0'),
    'nvme_phy': ('qcom-qmp-pcie-phy 1bfc000.phy', 'soc@0'),
    'wlan_phy': ('qcom-qmp-pcie-phy 1c0e000.phy', 'soc@0'),
    'nvme_port': ('pcieport 0006:00:00.0', 'pci0006:00'),
    'wlan_port': ('pcieport 0004:00:00.0', 'pci0004:00'),
    'nvme': ('nvme 0006:01:00.0', '0006:00:00.0'),
    'wlan': ('ath12k_wifi7_pci 0004:01:00.0', '0004:00:00.0'),
    'pwrctrl': ('pci-pwrctrl-pwrseq 1c08000.pcie:pcie@0:wifi@0', '1c08000.pcie'),
    'pmu': ('pwrseq-qcom_wcn wcn7850-pmu', 'platform'),
    'bt': ('hci_uart_qca serial0-0', 'serial0'),
    'keys': ('gpio-keys gpio-keys', 'platform'),
    'touch': ('mshw0485-touch spi0.0', 'spi0'),
    'dpu': ('msm_dpu ae01000.display-controller', 'ae00000.display-subsystem'),
}
PCI = dict.fromkeys(('nvme_port', 'wlan_port', 'nvme', 'wlan'), 'bus')
NOIRQ = PCI | {'soc': 'driver'} | dict.fromkeys(
    ('gcc', 'nvme_host', 'wlan_host', 'nvme_phy', 'wlan_phy', 'dpu'), 'power domain')
NORMAL = (PCI | {'reg_dummy': 'class'} | dict.fromkeys(
    ('soc', 'icc_1', 'icc_150', 'icc_174', 'icc_264', 'pwrctrl', 'pmu', 'keys'), 'bus')
    | dict.fromkeys(('bt', 'touch', 'dpu'), 'driver'))
OTHER_PHASE = re.compile(r'(?:(?:sync_filesystems|freeze_processes|syscore_suspend|syscore_resume|thaw_processes)\[0\]'
                         r'|console_resume_all\[3\]|CPU_(?:ON|OFF)\[(?:[1-9]|1[01])\]) (?:begin|end)')


def regular(path, limit):
    # A trace_pipe or FIFO must never turn post-processing into a live read.
    original = path.stat(follow_symlinks=False)
    if not stat.S_ISREG(original.st_mode) or not 0 < original.st_size <= limit:
        raise ValueError('not a bounded archive')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as f:
        info = os.fstat(fd)
        if not os.path.samestat(original, info) or info.st_size != original.st_size:
            raise ValueError('archive changed')
        data = f.read(limit + 1)
        if len(data) != info.st_size:
            raise ValueError('archive size changed')
        return data


def expected(phase):
    if phase == 'dpm_prepare':
        return dict.fromkeys((*DEVICES, 'nvme_phy_class', 'wlan_phy_class'), '')
    if phase.endswith('_noirq'):
        return {k: 'noirq ' + v for k, v in NOIRQ.items()}
    if phase.endswith(('_early', '_late')):
        return {k: phase.split('_')[-1] + ' ' + v for k, v in PCI.items()}
    return NORMAL


def identify(tag, parent):
    for name, (device, supplier) in DEVICES.items():
        if tag == device:
            if parent != supplier:
                raise ValueError('wrong parent')
            return name
    # The class instance number changes between boots.
    for name in ('nvme_phy', 'wlan_phy'):
        phy = DEVICES[name][0].split()[1]
        if parent == phy and re.fullmatch(r'phy phy-' + re.escape(phy) + r'\.[0-9]+', tag):
            return name + '_class'
    return None


def callbacks(records, phase, leader, begin, end):
    required = expected(phase)
    direction = 'resume' if phase.startswith('dpm_resume') else 'suspend'
    active, selected, order = {}, {}, []
    count = 0
    for stamp, task, event, data in records:
        if event == 'device_pm_callback_start':
            m = re.fullmatch(r'(.+), parent: (.+), ([a-z ]*)\[' + direction + r'\]', data)
            if not m or task in active or (phase == 'dpm_prepare' and task != leader):
                raise ValueError('invalid or overlapping callback')
            tag, parent, kind = m.groups()
            name = identify(tag, parent)
            if name:
                if name in order or name not in required or kind != (required[name] + ' ' if required[name] else ''):
                    raise ValueError('unexpected callback')
                order.append(name)
            active[task] = (tag, stamp, name)
        else:
            if task not in active:
                raise ValueError('missing callback start')
            tag, start, name = active.pop(task)
            if data != tag + ', err=0':
                raise ValueError('unpaired callback or error')
            count += 1
            if name:
                selected[name] = {'start_us': start - begin, 'duration_us': stamp - start,
                                  'phase_task': task == leader}
    if active or selected.keys() != required.keys():
        raise ValueError('incomplete phase')
    result = {'duration_us': end - begin, 'pairs': count, 'callbacks': {k: selected[k] for k in order}}
    if phase.endswith('_noirq'):
        left, right = selected['nvme_host'], selected['wlan_host']
        left_end = left['start_us'] + left['duration_us']
        right_end = right['start_us'] + right['duration_us']
        result['wlan_start_minus_nvme_end_us'] = right['start_us'] - left_end
        result['host_overlap_us'] = max(0, min(left_end, right_end) - max(left['start_us'], right['start_us']))
    return result


def project(raw):
    cycles = []
    # These two trace_pipe archives both end in dpm_complete, one mid-line.
    # Require a complete transition *into* that phase for every result. Never
    # accept a partial target phase or join callbacks across two cycles.
    index, leader, begin, last, tail, entered = 0, None, None, -1, None, False
    if b'LOST' in raw:
        raise ValueError('trace loss marker')
    lines = raw.decode('ascii').split('\n')
    for i, line in enumerate(lines):
        if len(line) > 1024:
            raise ValueError('oversized record')
        if i == len(lines) - 1:
            if line and tail is None:
                raise ValueError('partial line')
            break  # ignore a non-newline-terminated fragment only in dpm_complete
        m = LINE.fullmatch(line)
        if not m:
            raise ValueError('invalid line or trace loss')
        task, sec, us, event, data = m.groups()
        stamp = int(sec) * 1_000_000 + int(us)
        if stamp < last or event not in EVENTS:
            raise ValueError('unordered or unexpected trace')
        last = stamp
        if event == 'suspend_resume' and data.startswith('suspend_enter'):
            if data == 'suspend_enter[3] begin' and leader is None and tail is None:
                leader, index, cycle, entered = task, 0, {}, False
            elif data == 'suspend_enter[3] end' and leader == task and not entered:
                entered = True
            else:
                raise ValueError('wrong suspend or crossed cycles')
        elif event == 'suspend_resume' and data.startswith(('dpm_', 'machine_suspend')):
            if tail == task and data == 'dpm_complete[16] end':
                tail = None
                continue
            if task != leader or not entered:
                raise ValueError('wrong phase task')
            if index == len(PHASES):
                if data != 'dpm_complete[16] begin':
                    raise ValueError('missing complete boundary')
                cycles.append(cycle)
                tail, leader = leader, None
                continue
            phase = PHASES[index]
            number = 3 if phase == 'machine_suspend' else 16 if phase.startswith('dpm_resume') else 2
            edge = 'begin' if begin is None else 'end'
            if data != f'{phase}[{number}] {edge}':
                raise ValueError('wrong phase order')
            if begin is None:
                begin, records = stamp, []
            else:
                if phase != 'machine_suspend':
                    cycle[phase] = callbacks(records, phase, leader, begin, stamp)
                index += 1
                begin = None
        elif event == 'suspend_resume':
            if begin is not None or tail is not None or not OTHER_PHASE.fullmatch(data):
                raise ValueError('unexpected phase marker')
        elif event.startswith('device_pm_callback_') and tail is None:
            if begin is None or PHASES[index] == 'machine_suspend':
                raise ValueError('callback outside phase')
            records.append((stamp, task, event, data))
    if not cycles or leader is not None:
        raise ValueError('no complete phases')
    return {'trace_sha256': hashlib.sha256(raw).hexdigest(), 'cycles': cycles,
            'last_complete_phase_unfinished': tail is not None, 'partial_final_line': bool(lines[-1])}


def archive(directory):
    date, release, boot, clocks = regular(directory / 'baseline', 1024).decode('ascii').splitlines()
    events = regular(directory / 'events', 1024).decode('ascii').splitlines()
    if (release != '7.4.0-rc4-Surface' or datetime.fromisoformat(date).utcoffset() is None
            or str(UUID(boot)) != boot or [c for c in clocks.split() if '[' in c or ']' in c] != ['[boot]']
            or sorted(events) != sorted('power/' + e for e in EVENTS)):
        raise ValueError('wrong archive metadata')
    return project(regular(directory / 'trace.log', 4 * 1024 * 1024))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path, help='private directory with baseline, events, trace.log')
    args = parser.parse_args()
    try:
        print(json.dumps(archive(args.archive), indent=2))
    except (OSError, ValueError, KeyError, IndexError, OverflowError):
        parser.exit(2, 'PM callbacks unavailable: check the archive, phases and callback pairs.\n')


if __name__ == '__main__':
    main()
