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
