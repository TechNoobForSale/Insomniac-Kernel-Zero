#!/usr/bin/env python3
"""Runs the baked kernel's own RAM code in the emulator of lab/mif/emu_test.py.

usage: emu_bake.py [--mhz 632] Image.inferno kallsyms.txt inferno_mif.ko [w0 .. r3]    (the module is only loaded, never run)

--mhz is the speed of the crossbar that bake_crossbar.py has put in, if it isn't 600.
"""
import os, random, struct, subprocess, sys, tempfile
here = os.path.dirname(os.path.abspath(__file__)); lab = here + '/../../lab/mif/'; SIX = 600
if sys.argv[1] == '--mhz': SIX = int(sys.argv[2]); del sys.argv[1:3]
exec(open(lab + 'emu_test.py').read().split('# ---- the scenarios')[0])

# ---- what probe would have left behind ------------------------------------
FREQ = [r64(VA['opp'] + 24 * i + 8) for i in range(13)]
if FREQ[0] == 1552000: exec(open(here + '/emu_limits.py').read()); sys.exit()       # built with --limits
TOP = FREQ[0]; assert 1744000 <= TOP <= 1904000 and FREQ[1:4] == [1552000, 1264000, 1026000] and [r64(VA['opp'] + 24 * i) for i in range(13)] == list(range(13))
LANES = [int(x, 16) for x in sys.argv[4:12]] or [(TOP - 1552000 + 22000) // 45000 * 0x101] * 4 + [0x303] * 4
VOLT = [900000, 837500, 756250, 700000, 662500] + [650000] * 8          # the new speed isn't in Samsung's voltage table and keeps its own
for i in range(13): w64(VA['opp'] + 24 * i + 16, 900000)                 # as in the image, before the driver starts
w32(VA['off'], 0); w32(VA['off'] + 4, 31250)                            # the owner's undervolt at 1552
w32(DATA + 0x11c, 900000); w64(DATA + 0x120, 1552000)
DF, PROFILE, GOV, DEV, REQ = HEAP + 0xd000, HEAP + 0xd800, HEAP + 0xd900, HEAP + 0xda00, HEAP + 0xdb00
w64(DATA, DEV); w64(DATA + 8, DF); w64(DF + 0x38, DEV); w64(DF + 0x2b0, PROFILE); w64(DF + 0x2b8, GOV)
w64(DF + 0x350, 1552000); w64(DF + 0x360, 100000); assert r64(0xffffffc001547b90) in (1552000, TOP); w64(DF + 0x368, TOP)
w64(PROFILE + 0x10, sym['exynos7_devfreq_mif_target']); w64(GOV + 0x20, stub('governor'))
HEAT = 0xffffffc001542758; w64(HEAT + 0xa0, 0); w32(HEAT + 0x98, 500)
want = {'gov': TOP}; off_opps = set(); cl = []; bts = []; order = []

# ---- the crossbar: Samsung's own switching code on its real registers. bake_crossbar.py makes 600 MHz of level 0. ----
# Here only the RAM's side of it. emu_crossbar.py has all clocks of the chip
XB = [r64(0xffffffc001543c38 + 32 * i + 8) // 1000000 for i in range(13)]; assert XB[:6] == [532, 532, 468, 400, 334, 334]
NEW = r32(0xffffffc00084472c) != 0xeb0002ff                              # the patch is in
IN = {7: 0, 8: 1, 9: 2, 10: 3, 11: 4, 12: 5, 13: 6, 14: 7, 15: 8, 16: 9, 17: 10, 18: 11}         # the driver's clock number -> source in the register
T0 = 0x10570000; CON, SELS, SEL, STAT, MFC = T0 + 0x130, T0 + 0x200, T0 + 0x208, T0 + 0x400, CLK + 0xa00
ON, LOCKED, PMS, SLOW = 1 << 31, 1 << 29, 0x3ff3f07, 117 << 16 | 3 << 8 | 1
regs[SELS], regs[SEL], regs[CON] = 0x101 | 2 << 16, 0x8802, SLOW | 0x20                # as on the phone: BUS1_PLL and MFC_PLL off
xb = dict(div=1, refs=[1, 0, 1, None], lock=0, dead=False, waits=0, locks=0, spins=0, guests=0, returned=0)
# struct clk of MFC_PLL, with the clk_composite that the kernel's own clock driver has built, so that Samsung's own functions switch it
sys.path.insert(0, here + '/..'); import clktree
tree = clktree.Tree(sys.argv[1], sys.argv[2]); real = tree.clk('mfc_pll'); HW = HEAP + 0xe500
u.mem_write(HW, bytes(tree.u.mem_read(tree.r64(real + 0x10), 0x100))); w64(HW, MFC); w64(MFC + 0x10, HW); w64(MFC + 8, HW + tree.r64(real + 8) - tree.r64(real + 0x10))
w64(MFC, HEAP + 0xe700); u.mem_write(HEAP + 0xe700, b'mfc_pll\0'); w64(MFC + 0x18, 0); w32(MFC + 0x50, 0); w32(MFC + 0x54, 1); del tree
def video(): v = regs[CON]; return 24 * (v >> 16 & 1023) / (v >> 8 & 63) / 2 ** (v & 7)
def count(): return r32(MFC + 0x50)
def crossbar():
    sel = regs[SEL] & 15; assert sel < 12
    if sel & 3 == 3: assert regs[CON] >> 31 and regs[CON] >> 29 & 1 | xb['guests'] | (count() > 0) and regs[SELS] >> 12 & 1, 'the crossbar has no steady clock'
    return [400, 668, 532, video()][sel & 3] / (1 << (sel >> 2)) / xb['div']
def rise(): xb['lock'] = 0 if S.get('instant') else random.randrange(1, 8)
def mfc_on():                                                            # what clk_enable() does with it, in the model
    if count() == 0:
        assert video() == 468, 'somebody gets MFC_PLL at %g MHz' % video(); regs[CON] |= ON; regs[SELS] |= 1 << 12; rise()
    w32(MFC + 0x50, count() + 1)
def mfc_off():
    assert count() > 0; w32(MFC + 0x50, count() - 1)
    if count() == 0: assert video() == 468; regs[SELS] &= ~(1 << 12); regs[CON] &= ~(ON | LOCKED)
def pll(i, by):
    if i == 3: mfc_on() if by > 0 else mfc_off()
    else: xb['refs'][i] += by; assert xb['refs'][i] >= 0
old_r, old_w = mmio_r, mmio_w
def mmio_r(uc, off, size, ud):
    if off == STAT: return sum((regs[SELS] >> 4 * i & 1) << 4 * i for i in range(4))
    return old_r(uc, off, size, ud)
def mmio_w(uc, off, size, v, ud):
    if off in (CON, SELS, SEL): assert xb['locks'] == 1 and size == 4, 'without clk_enable_lock()'
    if off == CON:
        was = regs[CON]
        if (v ^ was) & PMS: assert not (v | was) >> 31 and regs[SEL] & 3 != 3 and count() == 0, 'MFC_PLL changes while it runs'
        if v >> 31 and not was >> 31: rise()
        assert v & ~(ON | LOCKED | PMS) == 0x20; v = v & ~LOCKED | (was & LOCKED if v >> 31 and was >> 31 else 0)
    if off == SELS and not v >> 12 & 1: assert regs[SEL] & 3 != 3, 'the crossbar loses its clock'
    if off == SEL:
        assert xb['spins'] == 1 and v >> 4 == regs[SEL] >> 4, 'other switches, or without their lock'
        regs[SEL] = v
        if v & 15 == 3: assert video() == SIX and regs[CON] >> 29 & 1 and count() == 0
        else: assert v & 15 == 2 and xb['refs'][2] > 0; xb['returned'] += 1
        fast(); return
    old_w(uc, off, size, v, ud)
def xb_call(n):
    """None: not about the crossbar"""
    if n in ('clk_enable_lock', 'clk_enable_unlock'): xb['locks'] += 1 if n[-6:] != 'unlock' else -1; assert xb['locks'] in (0, 1); return 77 if xb['locks'] else 0
    if n == '_raw_spin_lock_irqsave' and ga(0) == 0xffffffc001a36030: xb['spins'] += 1; assert xb['spins'] == 1; return 55
    if n == '_raw_spin_unlock_irqrestore' and ga(0) == 0xffffffc001a36030: xb['spins'] -= 1; assert xb['spins'] == 0 and ga(1) == 55; return 0
    if n == '__udelay':
        xb['waits'] += ga(0) == 5; assert ga(0) != 5 or xb['locks'] == 1, 'somebody could come in between'
        if regs[CON] >> 31 and not xb['dead'] and ga(0) == 5:
            xb['lock'] = max(0, xb['lock'] - 1)
            if not xb['lock']: regs[CON] |= LOCKED
        return 0
    if n == 'clk_set_parent' and ga(0) == CLK + 0x1600:
        new = IN[(ga(1) - CLK) // 0x100]; assert ga(1) - CLK & 0xff == 0
        old = xb.get('parent', 2)                                        # Linux only writes the register when its own books say something else
        if new == old: return 0
        pll(new & 3, 1); xb['parent'] = new
        assert regs[SEL] & 15 == old, 'Linux and the register disagree'; regs[SEL] = regs[SEL] & ~15 | new; pll(old & 3, -1); fast(); return 0
    if n == 'clk_set_rate' and ga(0) == CLK + 0x1700:
        xb['div'] = 1; hz = [400, 668, 532, 468][xb.get('parent', 2) & 3] * 1000000 >> (xb.get('parent', 2) >> 2); xb['div'] = -(-hz // ga(1)); fast(); return 0
    if n == 'clk_get_rate' and ga(0) >= CLK: return 0
def fast():
    if crossbar() > 532: assert NEW and crossbar() == SIX and S['mux'] == 'pll' and S['now'][0] * 1000 == TOP and S['uv'] >= 900000, 'too early for %g MHz' % crossbar()
def guest(on):
    """another block takes or leaves MFC_PLL, through the kernel's own clk_enable() and clk_disable()"""
    assert not xb['locks']; xb['guests'] += 1 if on else -1; run(sym['clk_enable' if on else 'clk_disable'], MFC)
    assert not xb['locks'] and not xb['spins'] and (not on or video() == 468 and regs[CON] >> 31 and regs[SELS] >> 12 & 1)

base_call = call
def call(n):
    if n == 'exynos7_devfreq_ccore_set_freq.isra.4': S['ccore'] = ga(1); return None      # the real one
    if n in ('clk_enable', 'clk_disable') and ga(0) == MFC: return None                  # too, with the patch in it
    v = xb_call(n)
    if v is not None: return v
    if crossbar() > 532 and xb['locks'] == 0:                            # the crossbar goes down before anything else does
        assert n != 'clk_set_parent' and not (n == 'regulator_set_voltage' and ga(1) & 0xffffffff < 900000), n
    if n == 'governor': w64(ga(1), want['gov']); return 0
    if n == 'dev_get_drvdata': assert ga(0) == DEV; return DATA
    if n == 'devfreq_recommended_opp':                                   # flags 1: not above, 0: not below
        f, ok = r64(ga(1)), [x for x in FREQ if x not in off_opps]
        up, down = [x for x in ok if x >= f], [x for x in ok if x <= f]
        x = (max(down) if down else min(ok)) if ga(2) & 1 else (min(up) if up else max(ok))
        w64(ga(1), x); return x
    if n == 'opp_get_freq': return ga(0)
    if n == 'opp_get_voltage': return VOLT[FREQ.index(ga(0))]
    if n == 'opp_disable': off_opps.add(ga(1)); order.append(ga(1)); return 0
    if n == 'update_devfreq': return None                                # the real one
    if n == 'exynos7420_cl_dvfs_stop': assert ga(0) == 3; cl.append(('stop', ga(1) & 0xffffffff)); S['cl'] = False; return 0
    if n == 'exynos7420_cl_dvfs_start': assert ga(0) == 3; cl.append('start'); S['cl'] = True; return 0
    if n == 'exynos7_update_bts_param': bts.append(ga(0)); return 0
    if n == 'pm_qos_request_active': return 1
    if n == 'pm_qos_update_request':
        assert not held; want['gov'] = max(want.get('others', 0), ga(1) & 0xffffffff)
        S['qos'] = ga(1) & 0xffffffff; return 0
    return base_call(n)
for n in ('dev_get_drvdata', 'devfreq_recommended_opp', 'opp_get_freq', 'opp_get_voltage', 'opp_disable', 'exynos7420_cl_dvfs_stop',
          'exynos7420_cl_dvfs_start', 'exynos7_update_bts_param', 'pm_qos_update_request', 'rcu_read_lock', 'rcu_read_unlock',
          '__rcu_read_lock', '__rcu_read_unlock', '__udelay', 'clk_get_rate', 'exynos_ss_freq', 'clk_enable_lock', 'clk_enable_unlock', '_raw_spin_lock_irqsave', '_raw_spin_unlock_irqrestore',  'devfreq_update_status', 'dev_err', 'mod_delayed_work_on', 'queue_delayed_work_on', 'warn_slowpath_fmt'):
    if n in sym:
        if sym[n] not in hooks: u.hook_add(UC_HOOK_CODE, on_code, begin=sym[n], end=sym[n])
        hooks[sym[n]] = n
u.hook_add(UC_HOOK_CODE, on_code, begin=stub('governor'), end=stub('governor'))

# ---- probe fills in the voltages: the real loop with the real get_match_volt() ----
ASV, ROWS, FTAB = HEAP + 0xe000, HEAP + 0xe100, HEAP + 0xe200
opps = []
def probe_call(uc, a, n, d):
    if a == 0xffffffc00021ef78: u.reg_write(X[0], ASV)                   # the domain
    elif a == sym['opp_add']: opps.append((ga(1), ga(2))); u.reg_write(X[0], 0)
    u.reg_write(UC_ARM64_REG_PC, u.reg_read(UC_ARM64_REG_X30))
probe_hooks = [u.hook_add(UC_HOOK_CODE, probe_call, begin=a, end=a) for a in (0xffffffc00021ef78, sym['opp_add'])]
w32(ASV + 0x2c, 12); w32(ASV + 0x34, 1000000); w64(ASV + 0x38, ROWS); w32(DATA + 0x118, 13); w64(HEAP + 0xe300 + 0x38, FTAB)
for i in range(1, 13): w32(ROWS + 8 * (i - 1), FREQ[i]); w32(ROWS + 8 * (i - 1) + 4, VOLT[i])
for r, v in ((19, DATA), (20, DEV), (24, HEAP + 0xe300), (25, 0), (26, VA['opp']), (27, HEAP + 0xe400), (28, 24)): u.reg_write(X[r], v)
u.reg_write(UC_ARM64_REG_X29, STACK + 0xe0000)
u.reg_write(UC_ARM64_REG_SP, STACK + 0xe0000); u.emu_start(0xffffffc000844b00, 0xffffffc000844bac)
for h in probe_hooks: u.hook_del(h)
assert opps == list(zip(FREQ, VOLT)), opps
assert [r64(VA['opp'] + 24 * i + 16) for i in range(13)] == VOLT and [r32(FTAB + 4 * i) for i in range(13)] == FREQ
print('voltages:', ' '.join('%d:%d' % (f // 1000, v // 1000) for f, v in opps[:4]))

SETF, TARGET = sym['exynos7_devfreq_mif_set_freq'], sym['exynos7_devfreq_mif_target']
UVS = [900000, 806250] + VOLT[2:]
def check(lv):
    """the RAM runs at this level, with its own timings, delays and voltage"""
    mhz, uv, rows = S['now']
    assert abs(mhz * 1000 - FREQ[lv]) <= 1000 and S['mux'] == 'pll' and uv >= UVS[lv], (lv, S['now'])
    assert UVS[lv] <= S['uv'] <= UVS[lv] + (200000 if S.get('asleep') else 56250 if lv > 1 else 0), (lv, S['uv'])     # Samsung leaves its bus PLL margin on at times
    six = NEW and lv == 0 and not xb['dead'] and not xb['guests']
    assert round(crossbar()) == (SIX if six else XB[lv]), (lv, crossbar(), xb)
    src = xb.get('parent', 2) & 3; assert not xb['locks'] and not xb['spins'] and video() == (SIX if six else 468)
    assert xb['refs'][:3] == [1 + (src == 0), int(src == 1), int(src == 2)] and count() == (src == 3) + xb['guests'], (lv, xb, count())
    assert regs[CON] >> 31 == (six or count() > 0) and regs[SEL] >> 4 == 0x880
    assert rows == [rows[0]] * 4 and offs() == (LANES if lv == 0 else [0] * 8), (lv, offs())
    return rows[0]

# ---- the row is the one the tests on the phone ran with -------------------
with tempfile.TemporaryDirectory() as d:
    open(d + '/r.c', 'w').write('#include <stdio.h>\n#include "%s"\nint main(void){struct mif_row r; if (mif_make_row(%d, 32, &r)) return 1;'
        'printf("%%u %%u %%u %%u %%u %%u %%u %%u %%u %%u %%u", r.rfcpb, r.row, r.data, r.power, r.fetch, r.con3_set1, r.con3_set0, r.train, r.mr2, r.con1_set1, r.con1_set0);}' % (os.path.abspath(lab) + '/mif_rows.h', TOP // 1000))
    subprocess.run(['gcc', '-o', d + '/r', d + '/r.c'], check=True)
    R = [int(x) for x in subprocess.run([d + '/r'], check=True, capture_output=True, text=True).stdout.split()]
D = [r32(VA['drex'] + 4 * i) for i in range(16)]; P = [r32(VA['phy'] + 4 * i) for i in range(24)]
assert D[:5] == R[:5] and P[12:14] == R[5:7] and D[11] == R[8] and P[4:6] == R[9:11], ([hex(x) for x in D], [hex(x) for x in R])
print('row', TOP // 1000, ' '.join('%x' % x for x in D[:5]))

# ---- every switch between two levels, both ways ---------------------------
seen = {}; cur = 1
def go(new):
    global cur
    S['now'] = None; del log[:]; run(SETF, DATA, new, cur); assert not held
    r = check(new); assert seen.setdefault(new, r) == r, (new, r); cur = new
levels = [i for i in range(13) if i != 8]
for a in levels:
    for b in levels:
        if a != b:
            if cur != a: go(a)
            go(b)
S['runs'] = []; random.seed(1872)
for _ in range(400):
    b = random.choice([x for x in levels if x != cur])
    go(b)
for mhz, uv, *_ in S['runs']: assert uv >= UVS[min(range(13), key=lambda i: abs(FREQ[i] / 1000 - mhz))]
assert seen[1] == (0x23, 0x46588652, 0x4732BBE0, 0x404A0336, 0x4E03, 0x60E)      # Samsung's 1552 row, untouched
if cur != 1: go(1)
print('switching passed,', len(S['runs']), 'random switches, crossbar', [SIX if NEW else 532] + XB[1:5])
if NEW:
    assert xb['waits'], 'it never had to wait'
    xb['dead'] = True
    for a in (1, 5, 9, 1): go(a); go(0); assert crossbar() == 532
    go(1); xb['dead'] = False; go(0); assert crossbar() == SIX; go(1)
    print('a source that never gets steady leaves the crossbar at 532 MHz')
    # other blocks come and go at any time, also several, at any level
    n = 0
    for _ in range(3000):
        what = random.random()
        if what < .15 and xb['guests'] < 3: before, back = crossbar(), xb['returned']; guest(1); n += before == SIX; assert crossbar() == (532 if cur == 0 else XB[cur]) and xb['returned'] == back + (before == SIX)
        elif what < .5 and xb['guests']: guest(0)
        else: go(random.choice([x for x in (0, 0, 0, 1, 2, 3, 4, 5, 9) if x != cur]))
        if cur == 0: assert (crossbar(), video()) == ((532, 468) if xb['guests'] else (SIX, SIX))                 # fast again as soon as the last one has left
    assert n > 30, n
    while xb['guests']: guest(0)
    go(1) if cur != 1 else 0
    print('%d times another block took the PLL away from %d MHz, always at 468, and the crossbar got it back at once' % (n, SIX))

# ---- the driver's own entry: limits, automatic voltage control ------------
def update():
    global cur
    del cl[:], log[:]; run(sym['update_devfreq'], DF)
    assert not held; f = r64(DF + 0x350); cur = FREQ.index(f); assert r64(DATA + 0x120) == f; check(cur); return f
def ask(f): want['gov'] = f; return update()
S['cl'] = True
assert ask(TOP) == TOP and cl == [('stop', 0)] and not S['cl']
assert ask(1552000) == 1552000 and cl == [('stop', 0), 'start'] and S['cl']
assert ask(1264000) == 1264000 and cl == [('stop', 2), 'start']
assert ask(TOP) == TOP and cl == [('stop', 0)] and not S['cl']
assert ask(1464000) == 1552000                                           # an old limit or request for 1464
assert ask(2 ** 32 - 1) == TOP
assert bts and max(bts) <= 12
if NEW:                                                                  # the regular check at the same speed tries again
    ask(TOP); assert crossbar() == SIX; update(); assert crossbar() == SIX
    guest(1); assert crossbar() == 532; w = xb['waits']; update(); assert crossbar() == 532 and xb['waits'] == w
    xb['dead'] = True; guest(0); assert crossbar() == 532; xb['dead'] = False; update(); assert crossbar() == SIX
    guest(1); assert ask(1264000) == 1264000; guest(0); ask(TOP); assert crossbar() == SIX
    print('the crossbar gets another try with the next check')
# somebody caps it at 1552 (devfreq max_freq), then lifts it
w64(DF + 0x368, 1552000); assert update() == 1552000; w64(DF + 0x368, TOP); assert update() == TOP

# ---- the heat rule: 4 and 5 stay fast with Samsung's faster refresh, 6 and 7 are limited ----
def poll(level):
    global cur
    S['heat'] = level; del cl[:]; run(sym['exynos7_devfreq_thermal_monitor'], HEAT); assert not held
    cur = FREQ.index(r64(DATA + 0x120)); check(cur)
    ref = {1: 0x300174, 2: 0x1800ba, 3: 0xc005d, 4: 0x6002e, 5: 0x30017, 6: 0x30017, 7: 0x30017}[level]
    assert all(regs[0x10800030 + i * 0x100000] == ref for i in range(4)), (level, hex(regs[0x10800030]))
    return r64(HEAT + 0xa0), r64(DATA + 0x120)
assert [poll(x) for x in (1, 3, 4, 5, 6, 7, 6, 5, 4, 3)] == [(TOP,) * 2] * 4 + [(1552000,) * 2] * 3 + [(TOP,) * 2] * 3

# ---- sleep: at 1552 with its full voltage, and nothing gets it back up before resume ----
SUSP, RESU = sym['exynos7_devfreq_mif_suspend'], sym['exynos7_devfreq_mif_resume']
w64(HEAP + 0xdc00, 100000); w64(DEV + 0x98, HEAP + 0xdc00)
for owner_max in (TOP, 1552000, 1264000, 0, 2 ** 40):
    want['others'] = TOP; w64(DF + 0x368, owner_max); f = ask(TOP); up = min(owner_max or TOP, TOP); assert f == up
    poll(2); assert run(SUSP, DEV) == 0 and not held
    low = min(up, 1552000); assert r64(DATA + 0x120) == low and offs() == [0] * 8 and S['now'][0] * 1000 == low and S['qos'] == 1552000
    cur = FREQ.index(low); assert S['uv'] == 837500 and regs[0x10800030] == 0xc005d                         # no undervolt in sleep
    S['asleep'] = True
    assert ask(TOP) == low and poll(3)[1] == low and poll(5)[1] == low and ask(2 ** 32 - 1) == low and poll(3)[1] == low
    S['asleep'] = False; assert run(RESU, DEV) == 0 and not held and S['qos'] == 100000
    assert r64(DF + 0x368) == (owner_max if owner_max <= TOP else TOP) and r64(DATA + 0x120) == up; cur = FREQ.index(up); S['asleep'] = up == low; check(cur); S['asleep'] = False      # same speed: sleep's voltage stays until the next switch, as in Samsung's kernel
# somebody locks it to the new speed as minimum and maximum: still 1552 in sleep
w64(DF + 0x368, TOP); want['others'] = 0; ask(TOP); w64(DF + 0x360, TOP); assert run(SUSP, DEV) == 0 and r64(DATA + 0x120) == 1552000
S['asleep'] = True; assert ask(100000) == 1552000 and ask(TOP) == 1552000; S['asleep'] = False
assert run(RESU, DEV) == 0 and r64(DATA + 0x120) == TOP; cur = 0; w64(DF + 0x360, 100000)
print('limits, heat and sleep passed')

# ---- cold phone: +37.5 mV, never above 900 mV, voltage control off only at the new speed ----
NB = DATA + 0x50
for f in (TOP, 1552000, 1264000):
    ask(f); lv = FREQ.index(f)
    for cold in (1, 0):
        w32(HEAP + 0xdd00, cold); del cl[:]; S['cl'] = None; before = S['uv']
        run(sym['exynos7_devfreq_mif_tmu_notifier'], NB, 1, HEAP + 0xdd00); assert not held
        print(f, 'cold' if cold else 'warm', S['uv'], cl)
        assert cl[0] == ('stop', {0: 0, 1: 0, 2: 2}[lv]) and cl[1:] == ([] if cold or lv == 0 else ['start'])
        assert S['uv'] == (min(before + 37500, 900000) if cold else VOLT[lv])

# ---- start-up: which chips and which memory get which speeds --------------
SP, TAIL = STACK + 0xe0000, 0xffffffc000844c98
def boot(fuse, maker=1, density=2):
    off_opps.clear(); del order[:]
    w32(DATA + 0x108, maker); w32(DATA + 0x12c, density); w32(DATA + 0x11c, 0)
    for r, v in ((19, DATA), (20, DEV), (21, 0xffffffc001543000), (22, 0xffffffc001547000), (24, fuse)): u.reg_write(X[r], v)
    u.reg_write(UC_ARM64_REG_SP, SP); u.emu_start(TAIL, 0xffffffc000844cec)
    assert u.reg_read(UC_ARM64_REG_PC) == 0xffffffc000844cec and u.reg_read(UC_ARM64_REG_SP) == SP
    return sorted(off_opps, reverse=True)
assert boot(0) == [348000]                                               # as before: 348 MHz is always off
assert boot(1) == boot(3) == [TOP, 1552000, 348000]                  # fused for less than 1552
assert boot(0, maker=0) == boot(0, density=3) == [TOP, 348000]       # memory without a row for it
assert [r32(0xffffffc001541080 + 0x40 + 4 * i) for i in range(5)] == [0x2323, 0x46588652, 0x4732bbe0, 0x404a0336, 0x4e03]
print('start-up passed'); print('ALL PASSED')
