#!/usr/bin/env python3
"""Join observed RPMh TCS programming to Command DB resource names."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import re

HEX = r'(?:0x[0-9a-fA-F]+|0)'
MSG = re.compile(rf'\brpmh_send_msg:\s+(\S+):\s+tcs\(m\):\s+\d+\s+\[(sleep|wake|active)\]'
                 rf'.*?\baddr:\s+({HEX})\s+data:\s+({HEX})(?:\s|$)')
ENTRY = re.compile(r'^(0x[0-9a-fA-F]+):\s+(\S+)(?:\s+\[([^]]*)\])?\s*$')
# The X1E80100 rpmhpd resources for which Linux submits an ARC corner index.
# Do not interpret unrelated ARC addresses or infer a rail voltage.
X1E_ARC_CORNERS = frozenset(f'{name}.lvl' for name in
                            ('cx', 'ebi', 'gfx', 'gmxc', 'lcx', 'lmx', 'mmcx', 'mx', 'mxc', 'nsp'))


def join(command_db, trace):
    resources = defaultdict(set)
    aux_data = defaultdict(set)
    slave = None
    for line in command_db.splitlines():
        if match := re.match(r'^Slave (\S+) \(', line):
            slave = match[1]
        elif match := ENTRY.fullmatch(line):
            address, name, aux = match.groups()
            address = int(address, 16)
            resources[address].add((slave, name))
            if slave == 'ARC' and name in X1E_ARC_CORNERS and aux is not None:
                tokens = aux.split()
                if len(tokens) % 2 == 0 and tokens and all(re.fullmatch(r'[0-9a-fA-F]{2}', b) for b in tokens):
                    aux_data[address].add(bytes.fromhex(aux))
    if not resources:
        raise ValueError('no Command DB entries parsed')
    messages = []
    for line in trace.splitlines():
        if 'rpmh_send_msg:' not in line:
            continue
        match = MSG.search(line)
        if not match:
            raise ValueError(f'unrecognized RPMh programming line: {line}')
        controller, state, addr, data = match.groups()
        names = sorted(resources.get(int(addr, 16), ()), key=lambda p: (p[0] or '', p[1]))
        message = {'controller': controller, 'state': state, 'address': addr, 'data': data,
                   'resources': [{'slave': kind, 'name': name} for kind, name in names]}
        if {kind for kind, _ in names} == {'BCM'}:
            # Next24 include/soc/qcom/tcs.h. Commit/valid bits are not votes.
            word = int(data, 16)
            message['bcm'] = {'commit': bool(word & (1 << 30)), 'valid': bool(word & (1 << 29)),
                              'vote_x': (word >> 14) & 0x3fff, 'vote_y': word & 0x3fff}
        if controller == 'apps_rsc' and len(names) == 1 and names[0][0] == 'ARC' and names[0][1] in X1E_ARC_CORNERS:
            corner = int(data, 16)
            maps = aux_data.get(int(addr, 16), ())
            raw_level = None
            if len(maps) == 1:
                levels = next(iter(maps))
                offset = 2 * corner
                if offset + 2 <= len(levels):
                    raw_level = int.from_bytes(levels[offset:offset + 2], 'little')
            # This is the raw metadata table, which can have padding and
            # retention entries skipped by rpmhpd; it is not a voltage or ACK.
            message['rpmhpd_arc'] = {'corner_index': corner, 'raw_aux_level': raw_level}
        messages.append(message)
    return {'observed': len(messages), 'messages': messages}


TRACE_ROW = re.compile(r'^\s*(.+?-\d+)\s+\[(\d+)\].*?\d+\.\d+:\s+(\w+):\s*(.*)$')
LOSS_HEADER = re.compile(r'(?m)^# entries-in-buffer/entries-written:\s*(\d+)/(\d+)\s+#P:(\d+)')
LOSS_CPU = re.compile(r'(?m)^--- .*/per_cpu/cpu(\d+)/stats ---$')


def loss_free(trace, stats):
    counts = LOSS_HEADER.search(trace)
    cpus = LOSS_CPU.split(stats)
    # Some kernels print one ring summary per CPU in debugfs but omit offline
    # CPUs; require the counters for every CPU advertised by the trace header.
    clean = (counts and counts[1] == counts[2] and int(counts[3]) > 0
             and len(set(cpus[1::2])) == len(cpus[1::2]) == int(counts[3]))
    if clean:
        for stat in cpus[2::2]:
            for field in ('overrun', 'commit overrun', 'dropped events'):
                if re.findall(rf'(?m)^\s*{field}:\s*(\d+)\s*$', stat) != ['0']:
                    clean = False
    return bool(clean)


def final_window(command_db, trace, stats, probes):
    """Only classify writes bracketed by the final same-context rebuild."""
    if not loss_free(trace, stats):
        return {'status': 'trace_loss_or_unverified'}
    rows = []
    for line in trace.splitlines():
        if match := TRACE_ROW.match(line):
            task, cpu, event, payload = match.groups()
            rows.append((task, cpu, event, payload, line))
        elif re.search(r'\b(?:rpmh_send_msg|rpmh_invalidate_\w+|rpmh_flush_return_\w+|suspend_resume):', line):
            return {'status': 'unparsed_trace_event'}
    begin = [i for i, r in enumerate(rows) if r[2:4] == ('suspend_resume', 'machine_suspend[3] begin')]
    end = [i for i, r in enumerate(rows) if r[2:4] == ('suspend_resume', 'machine_suspend[3] end')]
    if len(begin) != 1 or len(end) != 1 or begin[0] >= end[0]:
        return {'status': 'no_unique_deep_boundary'}
    handoff = rows[begin[0]]
    before = rows[:begin[0]]
    flushes = [i for i, r in enumerate(before) if r[2].startswith('rpmh_flush_return_') and r[0] == handoff[0]]
    if not flushes:
        return {'status': 'no_suspend_task_flush_observed'}
    end_flush = flushes[-1]
    flush = before[end_flush]
    if not re.search(r'\bresult=0(?:\s|$)', flush[3]):
        return {'status': 'final_suspend_task_flush_not_successful'}
    suffix = flush[2].removeprefix('rpmh_flush_return_')
    for event in (f'rpmh_invalidate_{suffix}', f'rpmh_flush_return_{suffix}'):
        profiles = [line.split()[1:] for line in probes.splitlines()
                    if line.split() and line.split()[0] == event]
        hits = sum(r[2] == event for r in rows)
        if profiles != [[str(hits), '0']]:
            return {'status': 'probe_loss_or_unverified'}
    marks = [i for i, r in enumerate(before[:end_flush])
             if r[:2] == flush[:2] and r[2] == f'rpmh_invalidate_{suffix}']
    if not marks or (len(flushes) > 1 and marks[-1] <= flushes[-2]):
        return {'status': 'cache_reuse_or_rebuild_not_observed'}
    if any(r[2].startswith(('rpmh_invalidate_', 'rpmh_flush_return_')) and r[:2] != flush[:2]
           for r in before[marks[-1]+1:]):
        return {'status': 'interleaved_programming_unattributed'}
    writes = [r for r in before[marks[-1]+1:] if r[2] == 'rpmh_send_msg']
    if not writes:
        return {'status': 'no_final_programming_observed'}
    if any(r[:2] != flush[:2] for r in writes) or any(r[2] == 'rpmh_send_msg' for r in before[end_flush+1:]):
        return {'status': 'interleaved_programming_unattributed'}
    result = join(command_db, '\n'.join(r[4] for r in writes))
    return {'status': 'observed_final_linux_rebuild', 'cpu': int(flush[1]), 'task': flush[0],
            'scope': 'Observed writes only; not the full TCS table or firmware arbitration.', **result}


def arc_window(command_db, trace, stats, probes, group):
    """Separate observed host requests/returns from actual TCS programming."""
    if not loss_free(trace, stats):
        return {'status': 'trace_loss_or_unverified'}
    if not re.fullmatch(r'denali_suspend_\d+', group):
        return {'status': 'invalid_trace_group'}
    events = {f'{api}_arc_return_{group}': api for api in ('rpmh_write', 'rpmh_write_async')}
    rows = []
    for line in trace.splitlines():
        if match := TRACE_ROW.match(line):
            rows.append((*match.groups(), line))
        elif any(f'{event}:' in line for event in (*events, 'suspend_resume', 'rpmh_send_msg')):
            return {'status': 'unparsed_trace_event'}
    markers = ('suspend_enter[3] begin', 'machine_suspend[3] begin', 'machine_suspend[3] end')
    marks = [[i for i, row in enumerate(rows) if row[2:4] == ('suspend_resume', marker)]
             for marker in markers]
    if any(len(m) != 1 for m in marks) or not marks[0][0] < marks[1][0] < marks[2][0]:
        return {'status': 'no_unique_deep_boundary'}
    for event in events:
        profiles = [line.split()[1:] for line in probes.splitlines() if line.split() and line.split()[0] == event]
        observed = sum(row[2] == event for row in rows)
        # The trace filter can discard non-ARC calls after a probe hit.
        if (len(profiles) != 1 or len(profiles[0]) != 2 or not profiles[0][0].isdigit()
                or int(profiles[0][0]) < observed or profiles[0][1] != '0'):
            return {'status': 'probe_loss_or_unverified'}
    result = []
    for index in range(marks[0][0] + 1, marks[1][0]):
        task, cpu, event, payload, line = rows[index]
        if event == 'rpmh_send_msg':
            message = join(command_db, line)['messages'][0]
            if 'rpmhpd_arc' not in message:
                continue
            message['kind'] = 'programming'
        elif event in events:
            match = re.search(rf'\bstate=([012]) addr=({HEX}) data=({HEX}) count=(\d+) result=(-?\d+)$', payload)
            if not match:
                return {'status': 'unparsed_arc_return'}
            state, addr, data, count, ret = match.groups()
            if count != '1':
                return {'status': 'unsupported_multi_command_return'}
            label = ('sleep', 'wake', 'active')[int(state)]
            # The resource catalog applies to requests too, but no controller
            # or programmed TCS is identified by this API return probe.
            decoded = join(command_db, f'rpmh_send_msg: unknown: tcs(m): 0 [{label}] addr: {addr} data: {data}')['messages'][0]
            message = {'kind': 'api_return', 'api': events[event], 'address': addr, 'data': data,
                       'state': label, 'resources': decoded['resources'], 'result': int(ret)}
        else:
            continue
        result.append({'task': task, 'cpu': int(cpu), **message})
    return {'status': 'observed_arc_activity' if result else 'no_arc_activity_observed', 'events': result,
            'scope': 'Only suspend-enter to firmware handoff. Not a cache snapshot, effective vote or firmware ACK.'}


def lpass_window(trace, stats, probes, group):
    """Report synchronous host returns separately from clock and rail state."""
    if not loss_free(trace, stats):
        return {'status': 'trace_loss_or_unverified'}
    if not re.fullmatch(r'denali_suspend_\d+', group):
        return {'status': 'invalid_trace_group'}
    events = {f'q6prm_mclk_result_{group}': ('mclk', r'id=(\S+) rate=(\S+) result=(-?\d+)'),
              f'wsa_unvote_return_{group}': ('core_release', r'core=(\S+) result=(-?\d+)'),
              f'wsa_vote_return_{group}': ('core_request', r'core=(\S+) result=(-?\d+)')}
    rows = []
    for line in trace.splitlines():
        if match := TRACE_ROW.match(line):
            rows.append(match.groups())
        elif any(f'{event}:' in line for event in events) or 'suspend_resume:' in line:
            return {'status': 'unparsed_trace_event'}
    boundaries = [[i for i, (_, _, event, payload) in enumerate(rows)
                   if (event, payload) == ('suspend_resume', f'machine_suspend[3] {edge}')]
                  for edge in ('begin', 'end')]
    if any(len(b) != 1 for b in boundaries) or boundaries[0][0] >= boundaries[1][0]:
        return {'status': 'no_unique_deep_boundary'}
    begin, end = (b[0] for b in boundaries)
    for event in events:
        profile = [p[1:] for line in probes.splitlines() if (p := line.split()) and p[0] == event]
        hits = sum(row[2] == event for row in rows)
        # The hit counter can include events dropped by ID filters. It must
        # cover all visible rows and report no missed return instances.
        if (len(profile) != 1 or len(profile[0]) != 2 or not profile[0][0].isdigit()
                or int(profile[0][0]) < hits or profile[0][1] != '0'):
            return {'status': 'probe_loss_or_unverified'}
    calls = []
    clocks = []
    for i, (task, _, event, payload) in enumerate(rows):
        phase = 'pre' if i < begin else 'post' if i > end else 'boundary'
        if event in ('clk_unprepare_complete', 'clk_prepare_complete'):
            clocks.append({'phase': phase, 'operation': event, 'clock': payload, 'task': task})
        if event not in events:
            continue
        op, pattern = events[event]
        fields = re.sub(r'^\([^)]*\)\s+', '', payload)
        if not (match := re.fullmatch(pattern, fields)):
            return {'status': 'unparsed_lpass_return'}
        try:
            values = [int(v, 0) for v in match.groups()]
        except ValueError:
            return {'status': 'unparsed_lpass_return'}
        if op == 'mclk':
            key, rate, result = values
            op = 'mclk_request' if rate else 'mclk_release'
        else:
            key, result = values
        calls.append({'phase': phase, 'operation': op, 'id': key, 'result': result, 'task': task})
    return {'status': 'observed_host_returns' if calls else 'no_target_return_observed',
            'scope': 'Missing returns do not establish firmware state; successful returns are not voltage readback.',
            'calls': calls, 'clock_edges': clocks}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('capture', type=Path, help='directory from --rpmh-votes')
    parser.add_argument('--final-window', action='store_true', help='report only loss-checked final Linux rebuild')
    parser.add_argument('--with-lpass', action='store_true', help='include boundary-checked LPASS host returns')
    parser.add_argument('--with-arc', action='store_true', help='include boundary-checked ARC requests and writes')
    args = parser.parse_args()
    if args.with_lpass and not args.final_window:
        parser.error('--with-lpass requires --final-window')
    try:
        cmd_db = (args.capture / 'cmd-db.txt').read_text()
        trace = (args.capture / 'trace.txt').read_text()
        report = (final_window(cmd_db, trace, (args.capture / 'trace-buffer-stats.txt').read_text(),
                               (args.capture / 'kprobe-profile.txt').read_text())
                  if args.final_window else join(cmd_db, trace))
        if args.with_lpass or args.with_arc:
            session = dict(line.split('=', 1) for line in (args.capture / 'session.txt').read_text().splitlines()
                           if '=' in line)
            stats = (args.capture / 'trace-buffer-stats.txt').read_text()
            probes = (args.capture / 'kprobe-profile.txt').read_text()
            group = session.get('trace_group', '')
            report = {'rpmh': report}
            if args.with_lpass:
                if session.get('lpass_rpmh') != '1':
                    raise ValueError('capture did not enable LPASS probes')
                report['lpass'] = lpass_window(trace, stats, probes, group)
            if args.with_arc:
                if session.get('arc_active') != '1':
                    raise ValueError('capture did not enable ARC probes')
                report['arc'] = arc_window(cmd_db, trace, stats, probes, group)
        print(json.dumps(report, indent=2))
    except (ValueError, OSError) as exc:
        parser.exit(2, f'invalid RPMh capture: {exc}\n')


if __name__ == '__main__':
    main()
