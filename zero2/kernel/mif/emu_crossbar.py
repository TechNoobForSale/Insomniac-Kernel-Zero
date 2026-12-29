#!/usr/bin/env python3
"""Runs the kernel from bake_crossbar.py next to the one it was made from, on the complete clock tree.

usage: emu_crossbar.py Image Image.crossbar kallsyms.txt [steps [seed [MHz]]]      (needs unicorn)

The tests that every way to 600 MHz has to pass are in kernel/phones.py. emu_bake.py tests the RAM's side of it: levels, limits, heat, sleep.
"""
import os, random, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + '/..')
import phones
from phones import INT_UV, VPP_MHZ, Speeds, UFS

old, new, kallsyms = sys.argv[1:4]; STEPS = int(sys.argv[4]) if len(sys.argv) > 4 else 400; SEED = int(sys.argv[5]) if len(sys.argv) > 5 else 600; MHZ = int(sys.argv[6]) if len(sys.argv) > 6 else 600
BASE = 0xffffffc000205000
A, B = open(old, 'rb').read(), open(new, 'rb').read(); assert len(A) == len(B)

# ---- the voltages, for all 14 tables and 16 chip grades: each level still gets what Samsung wants for the scalers' new speed ----
TABLES = [0xffffffc000000000 + x for x in (0xa8f310, 0xa90c58, 0xa925a0, 0xa93ee8, 0xa95830, 0xa97178, 0xa98ac0, 0xa9a408, 0xa9bd50, 0xa9d698, 0xa9efe0, 0xaa0928, 0xaa2270, 0xaa3bb8)]
rows = lambda d, t: [struct.unpack_from('<17I', d, t - BASE + 68 * k) for k in range(12)]
NOW = VPP_MHZ[:9] + [266, 178, 133]; most = 0
for t in TABLES:
    x, y = rows(A, t), rows(B, t); assert [r[0] for r in x] == [r[0] for r in y] == [k // 1000 for k in phones.INT_KHZ] and x[:9] == y[:9]
    for g in range(1, 17):
        for k in (9, 10, 11):
            need = min(x[j][g] for j in range(7, 12) if VPP_MHZ[j] >= NOW[k]); assert max(need, x[k][g]) <= y[k][g] == x[k - 1][g], (hex(t), g, k); most = max(most, y[k][g] - x[k][g])
print('INT voltages: enough for the new speeds in all %d tables, at most %.1f mV more than before' % (len(TABLES), most / 1000))

random.seed(SEED); phones.bootloader(6 if SEED % 2 else 3, MHZ)
a, b = phones.Phone(old, kallsyms), phones.Phone(new, kallsyms, int_uv=INT_UV[:9] + INT_UV[8:11])
P = phones.Pair(a, b, later=lambda: b.again())
P.both(lambda k: k.domain('pd-vpp', True)); P.both(lambda k: k.domain('pd-disp', True)); P.int_to(200000); P.same('start')
a.again(); b.again(); assert b.crossbar() == 532; P.same('the first minute after the start')
P.on(UFS); P.on(UFS, -1); assert b.crossbar() == 532 and not b.running(); P.same('the storage in the first minute'); print('until the RAM goes up nothing happens')
P.both(lambda k: k.ram_to(0)); assert b.crossbar() == MHZ and a.crossbar() == 532; P.same(MHZ); b.again(); assert b.crossbar() == MHZ
P.levels(); P.random_steps(STEPS); P.everybody(); P.storage(); P.never_steady()
b.ram_to(1); assert b.crossbar() == 532 and not b.running() and b.source_is() == Speeds.slow; b.on(UFS); b.on(UFS, -1); assert b.crossbar() == 532 and not b.running(); P.both(lambda k: k.ram_to(1)); P.same('1552')
# a bootloader with another setting for 468 MHz than the two that are known: nothing happens
b.guard = False
for other in (39 << 16 | 2 << 8, 78 << 16 | 2 << 8 | 1, 156 << 16 | 4 << 8 | 1, 468 << 16 | 12 << 8 | 1, 117 << 16 | 6 << 8): b.w32(phones.CON, other); b.ram_to(0); assert b.crossbar() == 532 and b.source_is() == other, hex(other); b.ram_to(1)
print('an unknown setting of the source: the crossbar stays at 532'); print('ALL PASSED')
