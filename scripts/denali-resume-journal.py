"""Project existing Denali kernel messages for a completed deep cycle.

No hardware access, journal follower or PM changes. Each clock is relative
to its own PM exit; neither measures time asleep or end-to-end wake latency.
"""

import argparse
import json
import re
import runpy
import subprocess
from collections import defaultdict
from pathlib import Path

journal = runpy.run_path(str(Path(__file__).with_name('denali-journal-window.py')))
US = journal['US']
TAIL = 5
TOUCH_TAIL = 90  # match the display projection; parked A1 retries can wait for lid opening
SPI = ('spi', '+spi:spi0.0')
TOUCH = r'mshw0485-touch spi0\.0: '
# Count only known stage names, never copy a stage, errno or lifetime counter.
FAILURE = (TOUCH + r'touch controller initialization failed stage='
           r'(idle|reset-response|device-descriptor|report-descriptor|heat-caps06|feedback-a1|feedback-a5|'
           r'set-feature05|get-feature70|set-feature70|wait-heat|invalid) ret=(-[0-9]+) failures=[0-9]+'
           r'(; waiting for OLED enable|; retrying)?')
DISPOSITION = {None: 'no_retry', '; waiting for OLED enable': 'parked', '; retrying': 'retry'}
TIMEOUT = {'feedback-a1': 'a1', 'set-feature05': 'feature05'}
# Require both the kernel device metadata and the driver prefix. Keep instance
# names for MHI and NVMe: those log records alone do not identify the PCI parent.
RULES = {
    (None, None): {
        'cpu_disable': r'Disabling non-boot CPUs \.\.\.',
        'cpu_enable': r'Enabling non-boot CPUs \.\.\.',
        'cpu11_up': r'CPU11 is up',
        'thaw_start': r'Restarting tasks: Starting',
        'thaw_done': r'Restarting tasks: Done',
    },
    ('mhi', '+mhi:mhi0'): {
        'mhi0_request': r'mhi mhi0: Requested to power ON',
        'mhi0_setup': r'mhi mhi0: Power on setup success',
        'mhi0_wait': r'mhi mhi0: Wait for device to enter SBL or Mission mode',
    },
    ('nvme', 'char0'): {
        'nvme0_queues': r'nvme nvme0: [0-9]+/[0-9]+/[0-9]+ default/read/poll queues',
    },
    ('pci', '+pci:0004:01:00.0'): {
        'qmi_delayed': (r'ath12k_wifi7_pci 0004:01:00\.0: qmi dma allocation failed '
                        r'\([0-9]+ B type [0-9]+\), will try later with small size'),
        'qmi_caps': (r'ath12k_wifi7_pci 0004:01:00\.0: chip_id 0x[0-9a-f]+ chip_family 0x[0-9a-f]+ '
                     r'board_id 0x[0-9a-f]+ soc_id 0x[0-9a-f]+'),
        'restart_timeout': r'ath12k_wifi7_pci 0004:01:00\.0: timeout while waiting for restart complete',
    },
    SPI: {
        'touch_reset': TOUCH + r'panel reset notification #[0-9]+',
        'touch_init': TOUCH + r'touch controller initialized recoveries=[0-9]+ resets=[0-9]+',
        'touch_heat': TOUCH + r'touch input ready after first valid Heat frame',
        'touch_a1_first_wait_timeout': TOUCH + r'feedback A1: wait for reply IRQ/pending failed: -110 \(response 0\)',
        **{f'touch_a1_dispatch_{n}': TOUCH + rf'dispatching post-resume A1 retry with OLED enabled \(attempt {n}/3\)'
           for n in (2, 3)},
    },
}
for role, address in (('nvme', '1bf8000'), ('wlan', '1c08000')):
    prefix = rf'qcom-pcie {address}\.pcie: '
    RULES['platform', f'+platform:{address}.pcie'] = {
        role + '_l2_timeout': prefix + r'Timeout waiting for L2 entry! LTSSM: 0x[0-9a-f]+',
        role + '_link': prefix + r'PCIe Gen\.[0-9]+ x[0-9]+ link up',
        role + '_link_failed': prefix + r'Link failed to come up\. LTSSM: [A-Za-z0-9._-]+',
    }

COMMON = {label for key, rules in RULES.items() if key != SPI for label in rules} | {'pm_entry', 'pm_exit'}
LEGACY = COMMON | {'touch_init', 'touch_failed', 'touch_retry'}
V2_LABELS = (COMMON | RULES[SPI].keys() | {'touch_other_failure'}
             | {f'touch_{stage}_timeout_{action}' for stage in TIMEOUT.values()
                for action in ('retry', 'no_retry')} | {'touch_a1_timeout_parked'})

# Keep instance and bus labels separate: neither a bus number nor an
# xhci-hcd.N.auto suffix is a physical receptacle identifier.
USB_PLATFORM = {}
for address in ('a600000', 'a800000'):
    prefix = rf'dwc3-qcom {address}\.usb: '
    USB_PLATFORM['platform', f'+platform:{address}.usb'] = {
        f'dwc3_{address}_hs_not_in_l2': prefix + r'port-1 HS-PHY not in L2',
        **{f'dwc3_{address}_icc_{op}_failed': prefix + rf'failed to {op} interconnect: -[1-9][0-9]*'
           for op in ('disable', 'enable')},
    }
for instance in (0, 1):
    prefix = rf'xhci-hcd xhci-hcd\.{instance}\.auto: '
    USB_PLATFORM['platform', f'+platform:xhci-hcd.{instance}.auto'] = {
        f'xhci{instance}_save_failed': prefix + r'Controller Save State failed(?: -[1-9][0-9]*|, USBSTS 0x[0-9a-f]{8})',
        f'xhci{instance}_save_error': prefix + r'Suspend Save Error \(SRE\), USBSTS 0x[0-9a-f]{8}',
        f'xhci{instance}_not_ready': prefix + r'Controller not ready at resume -[1-9][0-9]*',
        f'xhci{instance}_restore_timeout': prefix + r'WARN: xHC restore state timeout',
        f'xhci{instance}_reinit': prefix + r'xHC error in resume, USBSTS 0x[0-9a-f]{1,8}, Reinit',
        f'xhci{instance}_host_error': prefix + r'WARNING: Host System Error',
        f'xhci{instance}_abort_failed': prefix + r'Abort failed to stop command ring: -[1-9][0-9]*',
        f'xhci{instance}_not_responding': prefix + r'xHCI host controller not responding, assume dead',
        f'xhci{instance}_died': prefix + r'HC died; cleaning up',
        **{f'xhci{instance}_bus{bus}_port1_plc_timeout': prefix + rf'port {bus}-1 resume PLC timeout'
           for bus in range(1, 5)},
    }
RULES.update(USB_PLATFORM)
# Direct port 1 only, not downstream hubs. Address 1 belongs to the root.
NUMBER = r'([2-9]|[1-9][0-9]|1[01][0-9]|12[0-7])'
SPEED = r'(?:(?:low|full|high)-speed|SuperSpeed(?: Plus)?(?: Gen (?:1x2|2x1|2x2))?)'
USB = {
    'root_loss_notice': r'usb usb([1-4]): root hub lost power or was reset',
    'port1_disconnect': r'usb ([1-4])-1: USB disconnect, device number ' + NUMBER,
    **{f'port1_{op}': rf'usb ([1-4])-1: {op} {SPEED} USB device number {NUMBER} using xhci-hcd'
       for op in ('new', 'reset')},
}
USB_LABELS = ({label for rules in USB_PLATFORM.values() for label in rules}
              | {f'usb{bus}_{op}' for bus in range(1, 5) for op in USB})
FILTER = (r'^(?:PM: suspend (?:entry|exit)|(?:' + FAILURE + '|' + '|'.join(USB.values()) + '|'
          + '|'.join(pattern for rules in RULES.values() for pattern in rules.values()) + r')$)')


def usb_event(msg, device):
    for op, pattern in USB.items():
        if match := re.fullmatch(pattern, msg):
            bus = int(match[1])
            # hub_port_init(new) precedes usb_new_device's devt assignment.
            # A reset of a registered device, a disconnect or a root notice
            # must instead match the exact usbfs major and minor.
            if op == 'port1_new':
                expected = f'+usb:{bus}-1'
            else:
                number = 1 if op == 'root_loss_notice' else int(match[2])
                expected = f'c189:{(bus - 1) * 128 + number - 1}'
            if device == expected:
                return f'usb{bus}_{op}'
    return None


def classify(row):
    msg = row['MESSAGE']
    if not journal['kernel'](row) or not isinstance(msg, str) or len(msg) > 512:
        return None
    subsystem, device = row.get('_KERNEL_SUBSYSTEM'), row.get('_KERNEL_DEVICE')
    if any(v is not None and not isinstance(v, str) for v in (subsystem, device)):
        return None
    if subsystem == 'usb':
        return usb_event(msg, device)
    if subsystem == 'nvme':
        if not isinstance(device, str) or not re.fullmatch('c[1-9][0-9]*:0', device):
            return None
        device = 'char0'
    if (subsystem, device) == SPI and (failed := re.fullmatch(FAILURE, msg)):
        stage, ret, suffix = failed.groups()
        action = DISPOSITION[suffix]
        if action == 'parked' and (stage != 'feedback-a1' or ret != '-110'):
            return None
        if stage in TIMEOUT and ret == '-110':
            return f'touch_{TIMEOUT[stage]}_timeout_{action}'
        return 'touch_other_failure'
    rules = RULES.get((subsystem, device), {})
    return next((label for label, pattern in rules.items() if re.fullmatch(pattern, msg)), None)


def collect(boot):
    fields = ('_KERNEL_SUBSYSTEM', '_KERNEL_DEVICE', '_SOURCE_MONOTONIC_TIMESTAMP', '_SOURCE_BOOTTIME_TIMESTAMP')
    return journal['query'](boot, FILTER, fields, ('_TRANSPORT=kernel', 'SYSLOG_FACILITY=0'))


def summarize(events, info, version=3):
    # Recompute gaps even for previously minimized receipts. Never pick the
    # first/last of several attempts or add up overlapping device timelines.
    if type(version) is not int or version not in (1, 2, 3):
        raise ValueError('unknown projection')
    labels = {1: LEGACY, 2: V2_LABELS, 3: V2_LABELS | USB_LABELS}[version]
    tail = TAIL if version == 1 else TOUCH_TAIL
    start, upper = info['window_us_from_pm_exit']
    if (type(start) is not int or type(upper) is not int or not start < 0 <= upper <= tail * US
            or not isinstance(events, list) or not 2 <= len(events) <= journal['LIMIT']):
        raise ValueError('invalid window')
    received, source = start, start - US
    seen = defaultdict(list)
    for event in events:
        if not isinstance(event, list) or len(event) != 3:
            raise ValueError('invalid event')
        stamp, origin, label = event
        if not isinstance(label, str) or label not in labels:
            raise ValueError('invalid label')
        limit = (tail if label.startswith('touch_') else TAIL) * US
        if (type(stamp) is not int or type(origin) is not int or not received <= stamp <= min(upper, limit)
                or not source <= origin <= limit):
            raise ValueError('invalid timestamp, order or event')
        received, source = stamp, origin
        seen[label].append(origin)
    if (events[0][0] != start or events[0][2] != 'pm_entry' or len(seen['pm_entry']) != 1
            or events[0][1] >= 0 or abs(events[0][1] - start) > US
            or seen['pm_exit'] != [0] or [0, 0, 'pm_exit'] not in events):
        raise ValueError('inconsistent PM edges')

    # Only link announcements during a uniquely marked kernel resume. Keep
    # signed differences: a WLAN-first order must not turn into a speedup.
    gaps = {}
    if len(seen['cpu_enable']) == 1 and seen['cpu_enable'][0] < 0:
        anchor = seen['cpu_enable'][0]
        gaps['cpu_enable_to_exit'] = -anchor
        for name in ('cpu11_up', 'nvme_link', 'wlan_link', 'mhi0_request', 'qmi_caps', 'nvme0_queues', 'thaw_done'):
            if len(seen[name]) == 1 and anchor <= seen[name][0] <= 0:
                gaps['cpu_enable_to_' + name] = seen[name][0] - anchor
        if 'cpu_enable_to_nvme_link' in gaps and 'cpu_enable_to_wlan_link' in gaps:
            gaps['wlan_minus_nvme_link'] = seen['wlan_link'][0] - seen['nvme_link'][0]
    return {'format_version': version, **info, 'journal_us_printk_us_label': events, 'printk_gaps_us': gaps,
            'repeated': sorted(k for k, stamps in seen.items() if len(stamps) > 1)}


def project(rows, boot, target):
    (entry, leave), selected, info = journal['window'](rows, boot, target, lead_s=0, tail_s=TOUCH_TAIL)
    end = journal['printk_stamp'](leave)
    events = []
    for offset, row in selected:
        if row is entry:
            label = 'pm_entry'
        elif row is leave:
            label = 'pm_exit'
        else:
            label = classify(row)
        if label and (offset <= TAIL * US or label.startswith('touch_')):
            origin = journal['printk_stamp'](row)
            if origin is None or end is None:
                raise ValueError('missing or conflicting printk clock')
            events.append([offset, origin - end, label])
    return summarize(events, info)


def replay(saved, target, digest):
    if not digest or saved['cycle_sha256'] != digest or saved['pm_edges_sha256'] != journal['edge_digest'](target):
        raise ValueError('different cycle')
    start, end = [int(row['__MONOTONIC_TIMESTAMP']) for row in target]
    bounds = saved['window_us_from_pm_exit']
    if not isinstance(bounds, list) or len(bounds) != 2 or bounds[0] != start - end:
        raise ValueError('different PM window')
    info = {'pm_edges_sha256': journal['edge_digest'](target), 'pm_entry_us_from_pm_exit': start - end,
            'window_us_from_pm_exit': bounds}
    # Do not extend v1's five-second window or infer that v1/v2 looked
    # for USB events. Missing labels are not evidence of missing activity.
    return summarize(saved['journal_us_printk_us_label'], info, saved.get('format_version', 1))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--cycle', type=Path, help='completed battery JSONL')
    mode.add_argument('--archived', nargs=2, metavar=('BOOT_ID', 'EXIT_SECOND'),
                      help='legacy: full boot UUID and PM exit ISO second with timezone')
    parser.add_argument('--replay', type=Path, help='offline: reduced projection with original --cycle only')
    args = parser.parse_args()
    try:
        boot, target, digest = journal['selection'](args.cycle, args.archived)
        if args.replay:
            result = replay(json.loads(args.replay.read_bytes()), target, digest)
        else:
            result = project(collect(boot), boot, target)
        print(json.dumps({'cycle_sha256': digest, **result}, indent=2))
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, OverflowError, subprocess.SubprocessError):
        parser.exit(2, 'Resume timeline unavailable: check receipt, boot, journal and both clocks.\n')


if __name__ == '__main__':
    main()
