#!/usr/bin/env python3
"""Keeps the kernel off one or more 4 KB pages of a phone with a bad RAM cell.

usage: block_page.py dt.in dt.out ADDRESS [ADDRESS ...]    (physical addresses in hex, as miflab prints them)

Adds the pages to the memory reserve map of every device tree in Samsung's DTBH file. The kernel sets those
areas aside in arm64_memblock_init, before it hands out any memory. This is for ONE phone, never for a release.
"""
import struct, sys

src, dst = sys.argv[1:3]
pages = sorted({int(a, 16) & ~0xfff for a in sys.argv[3:]})
assert pages and all(0x40000000 <= p < 0xfe800000 for p in pages), 'not a RAM address'
d = bytearray(open(src, 'rb').read())
assert d[:4] == b'DTBH', 'not a Samsung device tree file'
u32 = lambda b, o: struct.unpack_from('>I', b, o)[0]

starts, i = [], 0
while (i := d.find(b'\xd0\x0d\xfe\xed', i)) >= 0:
    starts.append(i)
    i += u32(d, i + 4)
assert starts, 'no device tree inside'
for n, s in enumerate(starts):
    room = (starts[n + 1] if n + 1 < len(starts) else len(d)) - s
    total, struct_at, strings_at, rsv_at = struct.unpack_from('>4I', d, s + 4)
    t = bytes(d[s:s + total])
    e = rsv_at
    while struct.unpack_from('>QQ', t, e)[1]:
        assert struct.unpack_from('>QQ', t, e)[0] not in pages, 'already blocked'
        e += 16
    new = b''.join(struct.pack('>QQ', p, 0x1000) for p in pages)
    # the reserve map comes first, both other blocks lie behind it and move up
    assert e < struct_at < strings_at < total and total + len(new) <= room
    assert not any(d[s + total:s + room]), 'something lies behind the tree'
    t = bytearray(t[:e] + new + t[e:])
    struct.pack_into('>3I', t, 4, total + len(new), struct_at + len(new), strings_at + len(new))
    d[s:s + len(t)] = t
open(dst, 'wb').write(d)
print('%d device trees, blocked: %s' % (len(starts), ' '.join('%x' % p for p in pages)))
