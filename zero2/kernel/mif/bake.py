#!/usr/bin/env python3
"""Patches the GPU772 kernel image: Samsung's 1464 MHz limits, and optionally a faster RAM step.

usage: bake.py --limits Image Image.out
       bake.py --fast MHZ [--capped] Image Image.out kallsyms.txt LLVM_BIN_DIR [w0 w1 w2 w3 r0 r1 r2 r3]

--limits only lifts the two limits that hold the RAM at 1464 MHz. All speeds, timings and
voltages stay Samsung's, no code is added.

--fast also adds a new top speed, 1744 to 1904 MHz in steps of 4. 1872 and 1856 MHz failed
under a full 3D load on the test phone, 1792 and 1812 MHz passed.

--capped starts at 1552 MHz at most, until somebody writes the new speed in kHz to
/sys/class/devfreq/exynos7-devfreq-mif/max_freq. Use it for anything that goes on a phone.

The last eight are the PHY delay offsets at the new speed, write then read, one hex word
per channel, low byte = lines 0-7. The default is one value for every lane.
Every place is compared with what Samsung or the Zero kernel had there before it
changes, so any other image is refused.
"""
import argparse, hashlib, os, struct, subprocess, sys, tempfile

BASE = 0xffffffc000205000
CAVE, CAVE_END = 0xffffffc00020f340, 0xffffffc00020f800
OLD, GONE = 1552, 1464
UV = 900000

ap = argparse.ArgumentParser(usage=__doc__)
what = ap.add_mutually_exclusive_group(required=True)
what.add_argument('--limits', action='store_true')
what.add_argument('--fast', type=int, choices=range(1744, 1905, 4), metavar="MHZ")
ap.add_argument('--capped', action='store_true')
ap.add_argument('files', nargs='+')
arg = ap.parse_args()
FAST, capped = arg.fast, arg.capped
if len(arg.files) not in ((2,) if arg.limits else (4, 12)): ap.error('wrong number of files or delays')
src, out = arg.files[:2]
I = bytearray(open(src, 'rb').read())
orig = bytes(I)

def put(va, old, new, what):
    o = va - BASE
    assert len(old) == len(new) and I[o:o + len(old)] == old, '%s: unexpected content at %#x: %s' % (what, va, I[o:o + len(old)].hex())
    I[o:o + len(new)] = new
def u32(va, old, new, what): put(va, struct.pack('<I', old), struct.pack('<I', new), what)
def u64(va, old, new, what): put(va, struct.pack('<Q', old), struct.pack('<Q', new), what)
def get(va, n): return bytes(I[va - BASE:va - BASE + n])

# ---- Samsung's two 1464 MHz limits ----------------------------------------
G = BASE + 0x113c000
u64(G + 0x830, GONE * 1000, 0, 'GPU rule')
u32(0xffffffc000843bc8, 0x51001342, 0x51001b42, 'heat rule: sub w2, w26, #6')
u32(0xffffffc000843bd0, 0x71000c5f, 0x7100045f, 'heat rule: cmp w2, #1')
u32(0xffffffc000843bdc, 0x910bc000, 0x910bc800, 'heat rule: jump table from level 6')

# ---- the new speed --------------------------------------------------------
if FAST:
    kallsyms, llvm = arg.files[2:4]
    each = (FAST - OLD + 22) // 45                                   # a write delay moves one step per 45 MHz or so
    lanes = [int(x, 16) for x in arg.files[4:]] or [each * 0x101] * 4 + [0x303] * 4
    assert all(x >> 16 == 0 and (x & 0x7f) <= 30 and (x >> 8 & 0x7f) <= 30 for x in lanes)
    sym = {}
    for l in open(kallsyms):
        a, _, n = l.split()[:3]
        sym.setdefault(n, int(a, 16))

    # ---- the tables: level 1 becomes what level 0 was, level 0 is new ---------
    def units(ps, mhz, least=0): return max(least, -(-ps * mhz // 4000000))
    def timing(mhz):
        """the same formula as lab/mif/mif_rows.h, read latency 32"""
        u = lambda ps, least=0: units(ps, mhz, least)
        pb, xsr, ras = u(90000), u(187500) + 1, u(42000) + 1
        return dict(rfcpb=pb << 8 | pb,
                    row=u(180000) << 24 | u(10000, 5) << 20 | u(21000) << 16 | u(18000, 8) << 12 | u(63000) << 6 | ras,
                    data=u(10000) << 28 | u(18000) << 24 | u(7500) << 20 | 0x2bbe0,
                    power=u(40000) << 26 | xsr << 16 | u(7500, 3) << 8 | u(7500, 3) << 4 | u(14000, 6),
                    fetch=u(200000) << 8 | 3)

    u64(0xffffffc001543808, OLD * 1000, FAST * 1000, 'speed list, level 0')
    u64(0xffffffc001543820, GONE * 1000, OLD * 1000, 'speed list, level 1')
    assert get(0xffffffc001543810, 8) == struct.pack('<Q', UV)         # level 0 keeps this, see below

    def shift(va, size, make):
        a, b = get(va, size), get(va + size, size)
        put(va + size, b, a, 'row 1')
        put(va, a, make(a), 'row 0')
    def drex(a):
        w, t = list(struct.unpack('<16I', a)), timing(FAST)
        s = timing(OLD)
        assert (w[0], w[2], w[3], w[4]) == (s['rfcpb'], s['data'], s['power'], s['fetch']) and w[1] == s['row'] - 0x10000, 'timing formula'
        w[:5] = t['rfcpb'], t['row'], t['data'], t['power'], t['fetch']
        return struct.pack('<16I', *w)
    def phy(a):
        w = list(struct.unpack('<24I', a))
        assert w[12:14] == [0x0860e000, 0x0400060e], 'PHY row'      # Samsung wrote 1550
        w[12:14] = 0x08000000 | FAST << 12, 0x04000000 | FAST
        return struct.pack('<24I', *w)
    same = lambda a: a                                               # other memory: level 0 is switched off
    shift(0xffffffc0015413c0, 0x40, drex)                            # Samsung 6/8 Gb
    shift(0xffffffc001541700, 0x60, phy)
    for va in (0xffffffc001541080, 0xffffffc001541be0, 0xffffffc001541f20): shift(va, 0x40, same)
    shift(0xffffffc001542260, 0x60, same)
    pll = lambda rate, p, m: struct.pack('<Q4I', rate, p, m, 0, 0)
    PLL = 0xffffffc00153fe48
    row = get(PLL, 48)
    assert struct.unpack_from('<Q', row, 0)[0] == 3104000000 and struct.unpack_from('<Q', row, 24)[0] == 2928000000
    assert struct.unpack_from('<3I', row, 8) == (3, 388, 0) and struct.unpack_from('<3I', row, 32)[2] == 0, struct.unpack_from('<4I', row, 8)
    put(PLL + 24, row[24:], row[:24], 'PLL row 1')
    new = bytearray(row[:24]); struct.pack_into('<Q', new, 0, FAST * 2000000); struct.pack_into('<I', new, 12, FAST // 4)
    put(PLL, row[:24], bytes(new), 'PLL row 0')
    for va in (0xffffffc000b65360, 0xffffffc000b652f8):              # per level words that are the same for both
        n = 4 if va & 0xff == 0x60 else 8
        assert get(va, n) == get(va + n, n), hex(va)

    # ---- who asks for the top speed -------------------------------------------
    u64(0xffffffc001547b90, OLD * 1000, (OLD if capped else FAST) * 1000, 'highest speed at start')
    assert get(0xffffffc001547b28, 8) == struct.pack('<Q', OLD * 1000)        # start and sleep: stays
    u32(G + 0x8f4, GONE * 1000, OLD * 1000, 'GPU list'); u32(G + 0x8f8, OLD * 1000, FAST * 1000, 'GPU list')
    for o in (0x920, 0x950, 0x980, 0x9b0): u32(G + o, OLD * 1000, FAST * 1000, 'GPU table')
    for i in range(5): u32(BASE + 0x132d8b8 + 4 * i, OLD * 1000, FAST * 1000, 'CPU table')

    # ---- code -------------------------------------------------------------
    # A speed that isn't in Samsung's voltage table gets the highest voltage of the domain (1000 mV) from get_match_volt(),
    # not 0, so "use your own voltage if 0" never happens. Level 0 has to skip the table: cbnz w0 -> cbnz x5 (the level).
    u32(0xffffffc000844b40, 0x35000040, 0xb5000045, 'level 0 keeps its own voltage')
    fuse = 0xffffffc000844c9c                                        # chips fused for 1464: 1552 is too much for them
    def cond(va, to): return 0x54000000 | (to - va >> 2 & 0x7ffff) << 5
    u32(fuse, cond(fuse, 0xffffffc000844cc4), cond(fuse, 0xffffffc000844ca8), 'fused limit')
    u32(0xffffffc000844884, 0xb9481000, 0xb9482800, 'sleep voltage from level 1')

    here = os.path.dirname(os.path.abspath(__file__))
    NAMES = ('exynos7_devfreq_mif_preset', 'exynos7420_cl_dvfs_stop', 'exynos7420_cl_dvfs_start', 'exynos7_devfreq_set_tREFI_1x',
             'mutex_lock', 'mutex_unlock', 'update_devfreq', 'pm_qos_request_active', 'opp_disable')
    ext = {n: sym[n] for n in NAMES}
    ext.update(mif_data=0xffffffc001a36648, saved_max=0xffffffc001540564)
    with tempfile.TemporaryDirectory() as d:
        R = lambda *c: subprocess.run([os.path.join(llvm, c[0]), *c[1:]], check=True, capture_output=True, text=True).stdout
        R('clang', '-target', 'aarch64-linux-gnu', '-c', '-DFAST_KHZ=%d' % (FAST * 1000), '-DLANES=' + ','.join('%#x' % x for x in lanes), here + '/cave.S', '-o', d + '/c.o')
        R('ld.lld', '-Ttext=%#x' % CAVE, '-e', '%#x' % CAVE, *['--defsym=%s=%#x' % x for x in ext.items()], d + '/c.o', '-o', d + '/c.elf')
        R('llvm-objcopy', '-O', 'binary', '-j', '.text', d + '/c.elf', d + '/c.bin')
        code = open(d + '/c.bin', 'rb').read()
        at = {l.split()[2]: int(l.split()[0], 16) for l in R('llvm-nm', d + '/c.elf').splitlines()}
    assert at['new_preset'] == CAVE and CAVE + len(code) <= CAVE_END, hex(len(code))
    assert get(0xffffffc001540564, 4) == bytes(4) and get(0xffffffc001540568, 8) == bytes(8)
    put(CAVE, bytes(len(code)), code, 'padding')

    def bl(va, to): return 0x94000000 | (to - va >> 2 & 0x3ffffff)
    for va, old, new in ((0xffffffc000843394, 'exynos7_devfreq_mif_preset', 'new_preset'),
                         (0xffffffc000844778, 'exynos7420_cl_dvfs_stop', 'new_cl_stop'),
                         (0xffffffc0008447a0, 'exynos7420_cl_dvfs_start', 'new_cl_start_target'),
                         (0xffffffc0008436fc, 'exynos7420_cl_dvfs_stop', 'new_cl_stop'),
                         (0xffffffc0008437c0, 'exynos7420_cl_dvfs_stop', 'new_cl_stop'),
                         (0xffffffc0008437ec, 'exynos7420_cl_dvfs_start', 'new_cl_start_tmu'),
                         (0xffffffc00084486c, 'exynos7_devfreq_set_tREFI_1x', 'new_suspend'),
                         (0xffffffc000844830, 'pm_qos_request_active', 'new_resume'),
                         (0xffffffc000844ce8, 'opp_disable', 'new_opp_disable')):
        u32(va, bl(va, sym[old]), bl(va, at[new]), new)

# ---- the name: voltage apps renew their saved list of stock voltages when it changes --------
ZERO, NAME = b'3.10.61-Insomniac Kernel Zero', b'3.10.61-Insomniac Inferno' + (b'%d' % FAST if FAST else b'')
def rename(va, size):
    old = get(va, size); assert old.count(ZERO) == 1
    put(va, old, old.replace(ZERO, NAME).ljust(size, bytes(1)), 'name')
rename(0xffffffc0012c06fe, 65)                                   # init_uts_ns: uname, /proc/version
banner = 0xffffffc000a88078
rename(banner, I.index(0, banner - BASE) - (banner - BASE))      # the first line of the kernel log

open(out, 'wb').write(I)
diff = [i for i in range(len(I)) if I[i] != orig[i]]
print('%d bytes changed' % len(diff) + (', %d of new code, %d MHz, lanes %s%s' % (len(code), FAST, ' '.join('%04x' % x for x in lanes), ', capped' if capped else '') if FAST else ', limits only'))
print(hashlib.sha256(I).hexdigest(), out)
