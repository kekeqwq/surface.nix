#!/usr/bin/env python3
"""Expand the Live Terminus bitmap to 24x48, preserving its Unicode map."""
import gzip
from pathlib import Path
import struct
import sys


def scale(data):
    magic, version, start, flags, count, size, height, width = struct.unpack_from('<8I', data)
    if magic != 0x864ab572 or version != 0 or start < 32 or count not in (256, 512):
        raise ValueError('expected a PSF2 console font')
    table = data[start + count * size:]
    if (width, height, size) != (16, 32, 64) or len(data) < start + count * size:
        raise ValueError('expected a full 16x32 Terminus font')
    if flags not in (0, 1) or (flags and table.count(255) != count) or (not flags and table):
        raise ValueError('invalid Unicode map')
    result = bytearray(struct.pack('<8I', 0x864ab572, 0, 32, flags, count, 144, 48, 24))
    for glyph in range(count):
        raw = data[start + glyph * size:start + (glyph + 1) * size]
        for y in range(48):
            row = int.from_bytes(raw[2 * (y * 2 // 3):][:2], 'big')
            bits = 0
            for x in range(24):
                bits = (bits << 1) | ((row >> (15 - x * 2 // 3)) & 1)
            result.extend(bits.to_bytes(3, 'big'))
    return result + table


if __name__ == '__main__':
    source = Path(sys.argv[1]).read_bytes()
    if source.startswith(b'\x1f\x8b'):
        source = gzip.decompress(source)
    Path(sys.argv[2]).write_bytes(scale(source))
