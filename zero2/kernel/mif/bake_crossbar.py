#!/usr/bin/env python3
"""The crossbar between CPU, GPU and RAM runs at 600 instead of 532 MHz while the RAM is at its highest level.

usage: bake_crossbar.py [--name TEXT] [--mhz 600] Image Image.out kallsyms.txt LLVM_BIN_DIR

Image must come from bake.py --fast --capped (gpu/bake_gpu.py and heat/bake_heat.py may have changed it too). The start, sleep and
all other RAM levels keep Samsung's clocks, so 600 MHz comes on together with the RAM step after the boot, and somebody who limits
the RAM to 1552 MHz has 532 MHz again. cave_crossbar.S takes MFC_PLL while nobody else uses it, and gives it back before anybody else
gets it. The display's scalers are moved from MFC_PLL to CCI_PLL, so that it is free most of the time: INT 266, 200 and 100 give them
266, 177 and 133 instead of 234, 156 and 117 MHz, with the voltage of the next higher INT level.
Every place is compared with its old content first, so any other image is refused.
"""
import argparse, hashlib, os, struct, subprocess, sys, tempfile

BASE = 0xffffffc000205000
VPP_INT = 0xffffffc0008427ec                                          # vpp_get_int_freq(), gets new code
CAVES = {'.text': (0xffffffc000209640, 0xffffffc000209800), '.text.first': (0xffffffc00020f740, 0xffffffc00020f800), '.text.vpp': (VPP_INT, VPP_INT + 88)}      # the first two are unused padding
ROW, CCI = 0xffffffc001543c38, 0xffffffc001543f10                     # aclk_ccore_532[0] and its source
CALLS = 0xffffffc000843288, 0xffffffc0008433f0                        # exynos7_devfreq_mif_set_freq(): the crossbar's two steps
SAME = 0xffffffc00084472c                                             # exynos7_devfreq_mif_target(): compares old and new speed
GO, OUT = SAME + 8, 0xffffffc0008447ec
MFC_CLK, TOPC, MUX_LOCK = 0xffffffc001543328, 0xffffff80f8100000, 0xffffffc001a36030     # devfreq_mif_clk[10].clk
MFC = 0xffffffc00160bb58                                              # its entry in exynos7420_pll_clks[]
VPP = 0xffffffc001545ca8, 0xffffffc0015434e8                          # aclk_vpp0_400[], aclk_vpp1_400[]: one row per INT level
INT_LEVELS = 0xffffffc001543670                                       # devfreq_int_opp_list[]
INT_ASV = [0xffffffc000000000 + x for x in (0xa8f310, 0xa90c58, 0xa925a0, 0xa93ee8, 0xa95830, 0xa97178, 0xa98ac0, 0xa9a408, 0xa9bd50, 0xa9d698, 0xa9efe0, 0xaa0928, 0xaa2270, 0xaa3bb8)]
INT_MHZ = 560, 550, 540, 530, 520, 510, 500, 400, 334, 266, 200, 100

VPP_OLD = 'f2ec33a04afc75b8e63c073b1793058c909dde4ed873872666a4c937db327a7c'

ap = argparse.ArgumentParser(usage=__doc__)
ap.add_argument('--name')
ap.add_argument('--mhz', type=int, default=600)
ap.add_argument('files', nargs=4)
arg = ap.parse_args()
src, out, kallsyms, llvm = arg.files
assert arg.mhz in range(600, 657, 8), '600 to 656 MHz, 8 MHz apart. 668 MHz froze in 3DMark'
I = bytearray(open(src, 'rb').read()); orig = bytes(I)
def get(va, n): return bytes(I[va - BASE:va - BASE + n])
def put(va, old, new, what):
    assert len(old) == len(new) and get(va, len(old)) == old, '%s: unexpected content at %#x: %s' % (what, va, get(va, len(old)).hex())
    I[va - BASE:va - BASE + len(new)] = new
def text(va): return bytes(I[va - BASE:I.index(0, va - BASE)])
q = lambda *v: struct.pack('<%dQ' % len(v), *v)
sym = {}
for l in open(kallsyms):
    a, _, n = l.split()[:3]
    sym.setdefault(n, int(a, 16))

# ---- the image has a RAM step, and starts below it ------------------------
top, = struct.unpack('<Q', get(0xffffffc001543808, 8))
assert 1744000 <= top <= 1904000 and get(0xffffffc001543820, 8) == q(1552000), 'no RAM step in this image'
assert get(0xffffffc001547b90, 8) == q(1552000), 'the image must start at 1552 MHz (--capped)'

# ---- the things the new code relies on -------------------------------------
u64 = lambda va, n=1: struct.unpack('<%dQ' % n, get(va, 8 * n))
assert text(u64(MFC_CLK - 8)[0]) == text(u64(MFC + 24)[0]) == b'mfc_pll'
assert u64(MFC + 56)[0] == TOPC + 0x130 and u64(MFC + 72)[0] == TOPC + 0x200 and get(MFC + 64, 4) + get(MFC + 80, 4) + get(MFC + 116, 4) == struct.pack('<3I', 31, 12, 0), 'MFC_PLL'
assert get(MFC + 68, 4) == bytes(4), 'the empty place in its entry'
assert get(ROW, 32) == q(0, 532000000, 0, CCI) and get(CCI, 24) == q(CCI + 16, 1) + struct.pack('<2I', 22, 9)
assert get(0xffffffc00129b5f8, 16) == q(TOPC, 0x10570), 'mapping of the clock registers'
word = lambda va: struct.unpack('<I', get(va, 4))[0]
assert [word(x) for x in (0xffffffc000833bc0, 0xffffffc000833bc4, 0xffffffc000833be0, 0xffffffc000833bfc)] == [0xf0009015, 0x910002b5, 0x9100c2b5, 0xf9003275], 'lock of the switches'
assert word(sym['__clk_enable'] + 0x34) == 0xb9405260 and word(sym['__clk_enable'] + 0x54) == 0xf9400a60, 'struct clk'

# ---- the code -------------------------------------------------------------
here = os.path.dirname(os.path.abspath(__file__))
names = 'clk_enable_lock clk_enable_unlock samsung_composite_pll_enable samsung_composite_pll_disable _raw_spin_lock_irqsave _raw_spin_unlock_irqrestore __udelay'
ext = {n: sym[n] for n in names.split()}
ext.update(ccore_set_freq=sym['exynos7_devfreq_ccore_set_freq.isra.4'], mfc_clk=MFC_CLK, mfc_entry=MFC, int_levels=INT_LEVELS, target_go=GO, target_out=OUT)
added = 0
with tempfile.TemporaryDirectory() as d:
    R = lambda *c: subprocess.run([os.path.join(llvm, c[0]), *c[1:]], check=True, capture_output=True, text=True).stdout
    R('clang', '-target', 'aarch64-linux-gnu', '-c', *['-D%s=%#x' % x for x in dict(FAST=arg.mhz // 8, TOPC=TOPC, MUX_LOCK=MUX_LOCK).items()], here + '/cave_crossbar.S', '-o', d + '/c.o')
    open(d + '/c.ld', 'w').write('SECTIONS { %s /DISCARD/ : { *(.note*) } }' % ' '.join('%s %#x : { *(%s) }' % (n, a, n) for n, (a, _) in CAVES.items()))
    R('ld.lld', '-T', d + '/c.ld', '-e', 'new_ccore', *['--defsym=%s=%#x' % x for x in ext.items()], d + '/c.o', '-o', d + '/c.elf')
    new = {l.split()[2]: int(l.split()[0], 16) for l in R('llvm-nm', d + '/c.elf').splitlines()}
    for n, (start, end) in CAVES.items():
        R('llvm-objcopy', '-O', 'binary', '-j', n, d + '/c.elf', d + '/c.bin')
        code = open(d + '/c.bin', 'rb').read(); added += len(code); old = get(start, end - start)
        if start == VPP_INT: assert sym['vpp_get_int_freq'] == start and hashlib.sha256(old).hexdigest() == VPP_OLD, 'vpp_get_int_freq()'
        else: assert get(start - 8, end - start + 8) == bytes(end - start + 8), 'the padding is in use'
        assert len(code) <= end - start, 'no room for %d bytes in %s' % (len(code), n)
        put(start, old, code.ljust(end - start, b'\0'), n)
jump = lambda va, to, op: struct.pack('<I', op | to - va >> 2 & 0x3ffffff)
B, BL = 0x14000000, 0x94000000
for va in CALLS: put(va, jump(va, ext['ccore_set_freq'], BL), jump(va, new['new_ccore'], BL), 'crossbar call')
assert word(GO - 4) == 0x540005e0, 'the branch behind the comparison'
put(SAME, struct.pack('<I', 0xeb0002ff), jump(SAME, new['same_level'], B), 'same speed')
for n in ('enable', 'disable'):
    at = ext['samsung_composite_pll_' + n]; put(at, struct.pack('<I', 0xb9407403), jump(at, new['new_pll_' + n], B), 'PLL ' + n)

# ---- the display's scalers away from MFC_PLL ------------------------------
name_of = lambda i: text(u64(0xffffffc001542ac0 + 16 * i)[0]).decode()                    # devfreq_int_clk[], by number
def source(row):
    states, n = u64(u64(row + 24)[0], 2); assert n == 1
    return tuple(name_of(x) for x in struct.unpack('<2I', get(states, 8)))
for i, t in enumerate(VPP):
    mux = 'mout_aclk_vpp%d_400' % i
    assert u64(0xffffffc0015428c8 + 8 * (8 + i))[0] == t, 'list of the scalers'
    assert [u64(t + 32 * k, 3) for k in range(7, 12)] == [(7, 334000000, 0), (8, 266000000, 0), (9, 234000000, 0), (10, 156000000, 0), (11, 117000000, 0)], 'speeds of the scalers'
    assert source(t + 32 * 8)[0] == mux and 'cci_pll' in source(t + 32 * 8)[1] and all(source(t + 32 * k)[0] == mux and 'mfc_pll' in source(t + 32 * k)[1] for k in (9, 10, 11)), 'sources of the scalers'
    for k, hz in ((9, 266000000), (10, 178000000), (11, 133000000)): put(t + 32 * k + 8, get(t + 32 * k + 8, 8), q(hz), 'speed'); put(t + 32 * k + 24, get(t + 32 * k + 24, 8), get(t + 32 * 8 + 24, 8), 'source')
for t in INT_ASV:                                                      # and the voltage for it: one level up, for each of the 16 chip grades
    rows = [struct.unpack('<17I', get(t + 68 * k, 68)) for k in range(12)]
    assert tuple(r[0] for r in rows) == INT_MHZ and all(500000 <= x <= 1200000 for r in rows for x in r[1:]) and all(a >= b for r, s in zip(rows[8:], rows[9:]) for a, b in zip(r[1:], s[1:])), 'INT voltages'
    for k in (9, 10, 11): put(t + 68 * k + 4, struct.pack('<16I', *rows[k][1:]), struct.pack('<16I', *rows[k - 1][1:]), 'INT voltage')

# ---- the name, as in gpu/bake_gpu.py --------------------------------------
if arg.name:
    name = arg.name.encode(); assert b' ' not in name[:8] and len(name) < 60
    uts, banner = 0xffffffc0012c06fe, 0xffffffc000a88078
    old = text(uts); assert old.startswith(b'3.10.61-')
    put(uts, get(uts, 65), name.ljust(65, b'\0'), 'name')
    line = text(banner); size = len(line) + 1; assert line.count(old) == 1
    while I[banner - BASE + size] == 0 and size < 150: size += 1
    line = line.replace(old, name); assert len(line) < size, 'name too long'
    put(banner, get(banner, size), line.ljust(size, b'\0'), 'name')

open(out, 'wb').write(I)
print('%d bytes changed, %d of new code, crossbar %d MHz with the RAM at %d MHz' % (sum(a != b for a, b in zip(I, orig)), added, arg.mhz, top // 1000))
print(hashlib.sha256(I).hexdigest(), out)
