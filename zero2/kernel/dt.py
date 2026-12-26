"""Finds properties in the G928F's device tree file (dt.img, "DTBH" version 2)."""
import struct

def props(d):
    """{node path: {name: (offset, value)}} of the tree for board revision 9 and later"""
    assert struct.unpack_from('<4sII', d) == (b'DTBH', 2, 7)
    tree, = [t for t in (struct.unpack_from('<8I', d, 12 + 32 * i) for i in range(7)) if t[0] == 7420 and t[3] <= 9 <= t[4]]
    base = tree[5]
    magic, _, p, strings = struct.unpack_from('>4I', d, base)
    assert magic == 0xd00dfeed
    path, found = [], {}
    p += base
    while True:
        tag = struct.unpack_from('>I', d, p)[0]; p += 4
        if tag == 1:
            e = d.index(0, p); path.append(d[p:e].decode()); p += e - p + 4 & ~3
        elif tag == 2: path.pop()
        elif tag == 3:
            n, no = struct.unpack_from('>II', d, p); p += 8
            s = base + strings + no
            found.setdefault('/'.join(path), {})[d[s:d.index(0, s)].decode()] = (p, bytes(d[p:p + n])); p += n + 3 & ~3
        elif tag == 9: return found
        else: assert tag == 4

def put(d, place, old, new):
    at, now = place
    assert now == struct.pack('>I', old), (old, now)
    d[at:at + 4] = struct.pack('>I', new)
