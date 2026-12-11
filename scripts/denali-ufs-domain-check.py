#!/usr/bin/env python3
"""Verify Denali's two GCC UFS domains have only the expected disabled DT users."""
import json
from pathlib import Path
from struct import iter_unpack

GCC = 'soc@0/clock-controller@100000'
EXPECTED = {12: {'soc@0/phy@1d80000'}, 13: {'soc@0/ufshc@1d84000'}}
# Earlier Next24 still included the unused, disabled ICE DT consumer;
# the frozen ACWake DT does not reference the domain from that node.
OPTIONAL = {13: {'soc@0/crypto@1d88000'}}


def cells(path):
    data = path.read_bytes()
    if len(data) % 4:
        raise ValueError(f'{path}: unaligned DT cell data')
    return [n for n, in iter_unpack('>I', data)]


def inspect(root):
    providers = {}
    for prop in root.rglob('phandle'):
        values = cells(prop)
        if len(values) != 1 or values[0] == 0 or values[0] in providers:
            raise ValueError(f'{prop}: invalid or duplicate phandle')
        providers[values[0]] = prop.parent
    gcc, = cells(root / GCC / 'phandle')
    if cells(root / GCC / '#power-domain-cells') != [1]:
        raise ValueError('unexpected GCC power-domain specifier width')
    found = {domain: {} for domain in EXPECTED}
    for prop in root.rglob('power-domains'):
        values = cells(prop)
        i = 0
        while i < len(values):
            handle = values[i]
            if handle not in providers:
                raise ValueError(f'{prop}: unresolved power-domain phandle {handle:#x}')
            width, = cells(providers[handle] / '#power-domain-cells')
            args = values[i + 1:i + 1 + width]
            if len(args) != width:
                raise ValueError(f'{prop}: truncated power-domain specifier')
            if handle == gcc and args[0] in found:
                status = prop.parent / 'status'
                found[args[0]][str(prop.parent.relative_to(root))] = (
                    status.read_bytes().rstrip(b'\x00').decode('ascii') if status.exists() else 'okay (implicit)'
                )
            i += width + 1
    errors = []
    for domain, expected in EXPECTED.items():
        if not expected <= found[domain].keys() <= expected | OPTIONAL.get(domain, set()):
            errors.append(f'GCC domain {domain}: unexpected consumer inventory')
        for node, status in found[domain].items():
            if status != 'disabled':
                errors.append(f'GCC domain {domain}: {node} status={status!r}, expected disabled')
    return {'domains': found, 'errors': errors}


def main():
    try:
        data = inspect(Path('/sys/firmware/devicetree/base'))
    except (ValueError, OSError) as exc:
        raise SystemExit(f'cannot verify UFS DT consumers: {exc}') from None
    print(json.dumps(data, indent=2, sort_keys=True))
    return bool(data['errors'])


if __name__ == '__main__':
    raise SystemExit(main())
