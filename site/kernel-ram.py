#!/usr/bin/env python3
"""The least RAM, in bytes, the page boots a bzImage with (kernels.json
"min_ram", gen-kernels.sh): the same rule as header.js bootRamNeed. v86
copies the 32-bit part to 1 MiB, and a compressed kernel (boot protocol 2.08
or later with a payload_length) has its decompressor write up to
pref_address + init_size, which must be inside RAM (header.js
decompressorPastRam: at 18 MB debian-6.1-686 made v86 kill the tab).

A3u: a record made by an older page at a size this page refuses (32 MB for
debian-6.1-686) says so where it would boot it (filekey.js rdWithRam), before
it boots. Usage: kernel-ram.py BZIMAGE (prints the number);
kernel-ram.py --self-test."""
import struct
import sys

V86_KERNEL_ADDR = 0x100000


def min_ram(b):
    if len(b) < 0x264 or b[0x202:0x206] != b"HdrS":
        return 0
    setup = ((b[0x1f1] or 4) + 1) * 512
    payload = len(b) - setup
    version = struct.unpack_from("<H", b, 0x206)[0]
    need = V86_KERNEL_ADDR + payload
    # (header.js kernelEnd: init_size from 2.10 on, a pref_address at 1 MiB or above.)
    pref = struct.unpack_from("<I", b, 0x258)[0]
    if version >= 0x208 and struct.unpack_from("<I", b, 0x24c)[0] and version >= 0x20a and pref >= V86_KERNEL_ADDR:
        need = max(need, pref + struct.unpack_from("<I", b, 0x260)[0])
    return need


def self_test():
    def image(version, payload_length, pref, init_size, size=0x4000):
        b = bytearray(size)
        b[0x1f1] = 3
        b[0x202:0x206] = b"HdrS"
        struct.pack_into("<H", b, 0x206, version)
        struct.pack_into("<I", b, 0x24c, payload_length)
        struct.pack_into("<I", b, 0x258, pref)
        struct.pack_into("<I", b, 0x260, init_size)
        return bytes(b)
    cases = [
        (image(0x20f, 0x100, 0x1000000, 0x100c000), 0x200c000),   # debian-6.1-686: 32,816 KiB
        (image(0x20f, 0, 0x1000000, 0x100c000), 0x100000 + 0x4000 - 0x800),  # not compressed: the 32-bit part only
        (image(0x207, 0x100, 0x1000000, 0x100c000), 0x100000 + 0x4000 - 0x800),  # before 2.08: no payload_length
        (image(0x209, 0x100, 0x1000000, 0x100c000), 0x100000 + 0x4000 - 0x800),  # before 2.10: no init_size
        (image(0x20f, 0x100, 0x800, 0x100c000), 0x100000 + 0x4000 - 0x800),  # a pref_address below 1 MiB
        (bytes(0x300), 0),
    ]
    bad = [f"case {i}: {min_ram(b):#x}, want {want:#x}" for i, (b, want) in enumerate(cases) if min_ram(b) != want]
    for line in bad:
        print("self-test:", line)
    print("self-test:", "ok" if not bad else f"{len(bad)} failed")
    return 1 if bad else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        sys.exit(self_test())
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    with open(sys.argv[1], "rb") as f:
        print(min_ram(f.read()))
