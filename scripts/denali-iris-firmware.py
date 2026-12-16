"""Check the optional, owner-supplied Denali Iris image outside the store.

Structural screening only. Linux's MDT loader and the platform PAS service
remain responsible for loading and authenticating the image, respectively.
"""
import argparse
import hashlib
import re
import struct
from pathlib import Path

IRIS = 'qcom/x1e80100/microsoft/Denali/qcvss8380.mbn'
SOURCE = 'SurfaceUpdate/qcdx/qcvss8380.mbn'
VIDEO_BASE, VIDEO_SIZE = 0x87700000, 0x700000


def inspect_image(data):
    # Match the little-endian elf32 headers used by drivers/soc/qcom/mdt_loader.c.
    # The private firmware tree contains one complete MBN, not .bNN fragments.
    if len(data) < 52 or not data.startswith(b'\x7fELF\x01\x01\x01'):
        raise ValueError('expected little-endian ELF32 Iris firmware')
    offset, = struct.unpack_from('<I', data, 28)
    header, stride, count = struct.unpack_from('<HHH', data, 40)
    if header != 52 or stride != 32 or offset < header or count < 3 or offset + stride * count > len(data):
        raise ValueError('invalid Iris program header table')
    segments = []
    hashes = 0
    relocatable = False
    for i in range(count):
        kind, pos, _, addr, size, memory, flags, _ = struct.unpack_from('<8I', data, offset + i * stride)
        if size and pos + size > len(data):
            raise ValueError('truncated or split Iris firmware')
        if i == 0:
            if kind == 1 or size < offset + stride * count:
                raise ValueError('invalid MDT metadata segment')
        elif flags & (7 << 24) == (2 << 24):
            hashes += bool(size)
        elif kind == 1 and memory:
            if size > memory or addr + memory > 2**32:
                raise ValueError('invalid Iris load segment')
            segments.append((addr, addr + memory, size))
            relocatable |= bool(flags & (1 << 27))
    if hashes != 1 or not any(size for _, _, size in segments):
        raise ValueError('missing or ambiguous MDT hash or payload')
    base = min(a for a, _, _ in segments) if relocatable else VIDEO_BASE
    if any(a < base or ((b + 4095) & ~4095) > base + VIDEO_SIZE for a, b, _ in segments):
        raise ValueError('Iris payload does not fit the Denali video reservation')
    return hashlib.sha256(data).hexdigest()


def verify(root, digest):
    directory = root.resolve(strict=True)
    path = directory / IRIS
    if (directory.is_relative_to('/nix/store') or path.resolve(strict=True) != path
            or not path.is_file() or not re.fullmatch('[0-9a-f]{64}', digest)):
        raise ValueError('expected a private regular Iris file and its staged SHA-256')
    if inspect_image(path.read_bytes()) != digest:
        raise ValueError('Iris firmware does not match the staged SHA-256')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('sha256')
    args = parser.parse_args()
    try:
        verify(args.root, args.sha256)
    except (OSError, ValueError) as exc:
        parser.exit(1, f'Denali Iris firmware: {exc}\n')
