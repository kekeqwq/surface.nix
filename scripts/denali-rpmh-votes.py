#!/usr/bin/env python3
"""Join observed RPMh TCS programming to Command DB resource names."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import re

HEX = r'(?:0x[0-9a-fA-F]+|0)'
MSG = re.compile(rf'\brpmh_send_msg:\s+(\S+):\s+tcs\(m\):\s+\d+\s+\[(sleep|wake)\]'
                 rf'.*?\baddr:\s+({HEX})\s+data:\s+({HEX})(?:\s|$)')


def join(command_db, trace):
    resources = defaultdict(set)
    slave = None
    for line in command_db.splitlines():
        if match := re.match(r'^Slave (\S+) \(', line):
            slave = match[1]
        elif match := re.match(r'^(0x[0-9a-fA-F]+):\s+(\S+)', line):
            resources[int(match[1], 16)].add((slave, match[2]))
    if not resources:
        raise ValueError('no Command DB entries parsed')
    messages = []
    for line in trace.splitlines():
        if 'rpmh_send_msg:' not in line:
            continue
        match = MSG.search(line)
        if not match:
            raise ValueError(f'unrecognized RPMh sleep/wake line: {line}')
        controller, state, addr, data = match.groups()
        names = sorted(resources.get(int(addr, 16), ()), key=lambda p: (p[0] or '', p[1]))
        message = {'controller': controller, 'state': state, 'address': addr, 'data': data,
                   'resources': [{'slave': kind, 'name': name} for kind, name in names]}
        if {kind for kind, _ in names} == {'BCM'}:
            # Next24 include/soc/qcom/tcs.h. Commit/valid bits are not votes.
            word = int(data, 16)
            message['bcm'] = {'commit': bool(word & (1 << 30)), 'valid': bool(word & (1 << 29)),
                              'vote_x': (word >> 14) & 0x3fff, 'vote_y': word & 0x3fff}
        messages.append(message)
    return {'observed': len(messages), 'messages': messages}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('capture', type=Path, help='directory from --rpmh-votes')
    args = parser.parse_args()
    try:
        print(json.dumps(join((args.capture / 'cmd-db.txt').read_text(),
                              (args.capture / 'trace.txt').read_text()), indent=2))
    except (ValueError, OSError) as exc:
        parser.exit(2, f'invalid RPMh capture: {exc}\n')


if __name__ == '__main__':
    main()
