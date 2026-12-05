#!/usr/bin/env python3
"""Emit a static Linux x86-64 ELF for an explicit FEX CPU-only smoke test.

Expected stdout: DENALI_FEX_2612_X86_64_OK\n
Expected exit code: 42. No interpreter, libraries, GPU, or binfmt needed.
"""

import struct
import sys
from pathlib import Path


def main():
    if len(sys.argv) != 2:
        sys.exit(f"usage: {sys.argv[0]} ELF-OUTPUT")
    message = b"DENALI_FEX_2612_X86_64_OK\n"
    code = bytes.fromhex(
        "b8 01 00 00 00 bf 01 00 00 00"  # write(1, ...)
        "48 8d 35 13 00 00 00"  # lea [rip+19], rsi: message
        "ba"  # mov len, edx
    ) + struct.pack("<I", len(message)) + bytes.fromhex(
        "0f 05 b8 3c 00 00 00 bf 2a 00 00 00 0f 05"  # syscall; exit(42)
    )
    assert len(code) == 36
    base, ehsize, phsize = 0x400000, 64, 56
    size = ehsize + phsize + len(code) + len(message)
    ident = b"\x7fELF\x02\x01\x01" + b"\0" * 9
    ehdr = struct.pack("<16sHHIQQQIHHHHHH", ident, 2, 62, 1,
                       base + ehsize + phsize, ehsize, 0, 0, ehsize, phsize, 1, 0, 0, 0)
    phdr = struct.pack("<IIQQQQQQ", 1, 5, 0, base, base, size, size, 4096)
    path = Path(sys.argv[1])
    with path.open("xb") as output:
        output.write(ehdr + phdr + code + message)
    path.chmod(0o700)


if __name__ == "__main__":
    main()
