"""Two phones in the emulator, on the kernel's complete clock tree: a with Samsung's clocks, b with the crossbar at 600 MHz.

Used by lab/bus/test_crossbar.py (b has the module) and mif/emu_crossbar.py (b has the patched kernel). Both phones get the same INT levels,
RAM levels, power domains and other users of the clocks. After every step each of the clocks in the chip has to be the same in both, except
for the crossbar and the display's scalers, and every single write to a clock register is checked on the way.
"""
import os, random, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import clktree, world
from world import INT_KHZ, INT_UV, VPP_MHZ, CCORE, TOPC

SEL, CON, PMS = TOPC + 0x208, TOPC + 0x130, 0x3ff3f07                                # the crossbar's switch, MFC_PLL, and its M, P and S
UFS = 'top_sclk_phy_fsys1_26m'                                                       # the storage's 26 MHz
class Speeds: slow = fast = 0; mhz = 600
def bootloader(p, mhz=600):
    """MFC_PLL's P as the bootloader leaves it: 3 on the test phone, 6 in Samsung's source. Both make 468 MHz"""
    clktree.STOCK['mfc_pll'] = (39 * p, p, 1); Speeds.slow, Speeds.fast, Speeds.mhz = 39 * p << 16 | p << 8 | 1, mhz * p // 24 << 16 | p << 8, mhz

class Phone(world.World):
    """checks every write to a clock register"""
    patched = guard = False; worst = writes = 0
    def __init__(self, image, kallsyms, **more):
        super().__init__(image, kallsyms, **more)
        up = {}
        for n, h in self.hw.items():
            for p in h.get('parents', []): up.setdefault(p, []).append(n)
        self.up = up
        self.wires = {'mfc_pll', 'dout_sclk_mfc_pll', 'sclk_mfc_pll_a', 'sclk_mfc_pll_b', 'ffac_topc_mfc_pll_div2', 'ffac_topc_mfc_pll_div4', 'mout_mfc_pll_cmuc'}
        def under(n, seen):
            for c in up.get(n, []):
                if c not in seen: seen.add(c); under(c, seen)
            return seen
        self.can = under('mfc_pll', set()); self.xbar = under('mout_aclk_ccore_532', {'mout_aclk_ccore_532'}); self.vpp = under('mout_aclk_vpp0_400', {'mout_aclk_vpp0_400'}) | under('mout_aclk_vpp1_400', {'mout_aclk_vpp1_400'})
        isp = [n for n in self.can if n.startswith('dout_aclk_isp')]                    # Samsung registered their gates in front of the dividers
        self.ends = [n for n in self.can if self.hw[n]['kind'] == 'gate' and n not in self.wires or n not in up and n not in self.wires and n not in isp]
        # the storage's 26 MHz, set up by the bootloader
        h, d = self.hw['mout_sclk_phy_fsys1_26m'], self.hw['dout_sclk_phy_fsys1_26m']; assert self.call('clk_set_parent', self.clk('mout_sclk_phy_fsys1_26m'), self.clk('mout_mfc_pll_top1'), limit=20000000) == 0
        self.w32(d['rate'], self.r32(d['rate']) & ~(63 << d['bit']) | 17 << d['bit'])
        self.guard = True
    def source_is(self): return self.r32(CON) & PMS
    def running(self): return self.r32(CON) >> 31
    def after(self, a, old, v):
        self.writes += 1; v = self.r32(a)
        if not self.guard: return
        f = self.crossbar(); assert f, 'the crossbar has no clock'; self.worst = max(self.worst, f)
        if f > 532.1: assert self.patched and self.origin('dout_aclk_ccore_532')[-1] == 'mfc_pll' and self.uv[self.VR] == 900000 and (self.going[1] == 0 if self.going else self.level == 0), ('too fast', f, self.level, self.going)
        if a == SEL and (old ^ v) & 15 and v & 15 == 3 and self.patched and v & 15 != self.books(): assert self.r32(CON) >> 29 & 5 == 5, 'the source is not steady yet'
        if self.running() and self.source_is() == Speeds.fast:
            assert self.patched and self.locked, 'outside of the lock of clk_enable()'
            got = [n for n in self.ends if n not in self.xbar and self.hz(n) and self.origin(n)[-1] == 'mfc_pll']; assert not got, ('somebody gets 600 MHz', got)
        self.scalers()
    def books(self):
        """what the kernel believes: 2 = CCI_PLL, 3 = MFC_PLL"""
        p = self.r64(self.clk('mout_aclk_ccore_532') + 0x18); return {self.known['cci_pll']: 2, self.known['mfc_pll']: 3}.get(p, -1)
    def moved(self): self.scalers()
    def scalers(self):
        """Samsung's own table says how much voltage a speed of the scalers needs"""
        if not getattr(self, 'ok', 0) or 'pd-vpp' not in self.power or not hasattr(self, 'vpp'): return
        uv = self.uv[self.VI]; most = max(m for m, x in zip(VPP_MHZ, INT_UV) if x <= uv)
        for n in ('top_aclk_vpp0_400', 'top_aclk_vpp1_400'): f = self.hz(n) / 1e6; assert f <= most + 1, ('scaler too fast', f, most, uv)

class Pair:
    def __init__(self, a, b, moved=lambda: True, hold=lambda: 0, later=lambda: None):
        """moved: b's scalers don't use the source. hold: b keeps INT at least here. later: the regular check of b's RAM driver or module"""
        self.a, self.b, self.moved, self.hold, self.later = a, b, moved, hold, later; b.patched = True; self.wish = 400000
        self.gates = [n for n in b.ends if b.hw[n]['kind'] == 'gate' and n not in b.vpp and n not in b.xbar and not any(n in g.split() for g in world.GATES.values())]
        self.muxes = [n for n, h in b.hw.items() if h['kind'] == 'comp_mux' and n in b.can and n not in b.xbar and n not in b.vpp and n not in b.wires and 'pll' not in n]
        def reach(n):
            out, todo = [], [n]
            while todo:
                for c in b.up.get(todo.pop(), []): todo.append(c); out.append(c)
            return [c for c in out if c in self.gates]
        self.below = {n: reach(n) for n in self.muxes}
    def both(self, f): f(self.a); f(self.b)
    def int_to(self, khz): self.wish = khz; self.a.int_to(khz); self.b.int_to(max(khz, self.hold()))
    def same(self, state):
        """every clock that something is connected to runs alike in both"""
        a, b = self.a, self.b; fast = b.crossbar() > 532.1; lv = INT_KHZ.index(b.khz); moved = self.moved()
        for n in a.ends + [x for x in a.hw if a.hw[x]['kind'] == 'gate' and x not in a.can and x not in a.wires]:
            x, y = a.hz(n), b.hz(n)
            if n in a.xbar: assert abs(y - x * (Speeds.mhz / 532 if fast else 1)) < 1e6, (state, n, x, y)
            elif n in a.vpp and moved and x:
                want = {9: 266, 10: 532 / 3, 11: 133}.get(lv, VPP_MHZ[lv]) * 1e6; assert abs(x - VPP_MHZ[lv] * 1e6) < 1e6 and abs(y - want) < 1e6 and y >= x - 1, (state, n, x, y, lv)
            elif n == 'sclk_cci_pll_a' and moved: assert y in (x, 532e6)        # the way of CCI_PLL to the scalers
            else: assert x == y, (state, n, x, y, b.origin(n), a.origin(n))
        assert a.crossbar() == CCORE[a.level], (state, a.crossbar(), a.level)
    def should(self): return Speeds.mhz if self.b.users('mfc_pll') == 0 and self.b.level == 0 else CCORE[self.b.level]
    def parent(self, n, p): self.both(lambda k: self.set_parent(k, n, p))
    def set_parent(self, k, n, p): assert k.call('clk_set_parent', k.clk(n), k.clk(p), limit=20000000) == 0
    def on(self, g, by=1): self.both(lambda k: k.on(g, by))

    # ---- the tests that module and kernel have in common. The crossbar has 600 MHz at the start ----------------------------------------
    def levels(self):
        a, b = self.a, self.b
        for need in range(1000, 420000, 1000): assert b.call('vpp_get_int_freq', need) == a.call('vpp_get_int_freq', need)
        assert a.call('vpp_get_int_freq', 127000) == 200000                              # the test phone's screen needs this one
        print('the display still asks for the same INT levels as before')
        for x in INT_KHZ + INT_KHZ[::-1] + [random.choice(INT_KHZ) for _ in range(60)]: self.int_to(x); assert b.crossbar() == Speeds.mhz and b.users('mfc_pll') == 0; self.same(x)
        print('INT at every level: the crossbar keeps %d MHz, and the scalers are never slower than with Samsung' % Speeds.mhz)
        for x in [random.randrange(13) for _ in range(150)]: self.both(lambda k: k.ram_to(x)); assert b.crossbar() == self.should(); self.same(x)
        self.both(lambda k: k.ram_to(0)); print('RAM at every level: %d MHz only at the highest one' % Speeds.mhz)
    def random_steps(self, steps):
        """the video codec, the camera and all the others come and go at any time"""
        a, b = self.a, self.b; held, counts, back = [], {}, 0; stay = {n: b.source(n) for n in self.muxes}
        for _ in range(steps):
            r = random.random(); was = b.crossbar() == Speeds.mhz
            if r < .25: self.int_to(random.choice(INT_KHZ[7:] + INT_KHZ)); what = 'INT %d' % self.wish
            elif r < .40: x = random.choice([0, 0, 0, 1, 2, 3, 5, 9]); self.both(lambda k: k.ram_to(x)); what = 'RAM %d' % x
            elif r < .62: d = random.choice(list(world.GATES)); on = d not in b.power; self.both(lambda k: k.domain(d, on)); what = d + (' on' if on else ' off')
            elif r < .80 and not held:                                                   # a switch goes to the source, or somewhere else, and something behind it is switched on
                n = random.choice([x for x in self.muxes if self.below[x]]); near = [x for x in b.hw[n]['parents'] if x == 'mfc_pll' or x in b.can and 'mfc' in x]
                p = random.choice(near if near and random.random() < .8 else b.hw[n]['parents']); first = b.source(n); self.parent(n, p)
                g = random.choice(self.below[n]); held.append((g, n, first)); self.on(g); what = n + ' to ' + p + ', ' + g + ' on'
            elif held: g, n, first = held.pop(); self.on(g, -1); self.parent(n, first); what = g + ' off'
            else: what = 'nothing'
            back += was and b.crossbar() < 532.1 and b.level == 0
            self.same(what); counts[what.split()[0].split('_')[0]] = counts.get(what.split()[0].split('_')[0], 0) + 1
            if b.users('mfc_pll'): assert b.source_is() == Speeds.slow
            assert b.crossbar() == self.should(), (what, b.crossbar(), b.level, b.users('mfc_pll'))          # at once, without the regular check
            if random.random() < .3: self.later(); assert b.crossbar() == self.should(); self.same('later')
        while held: g, n, first = held.pop(); self.on(g, -1)
        for n, p in stay.items(): self.parent(n, p)
        for d in world.GATES: self.both(lambda k: k.domain(d, d in ('pd-vpp', 'pd-disp')))
        self.int_to(200000); self.both(lambda k: k.ram_to(0)); assert b.crossbar() == Speeds.mhz; self.same('quiet again')
        print('%d random steps %s: %d times somebody took the source while the crossbar had it, always at 468 MHz, and no other clock differed' % (steps, counts, back)); assert back or steps < 200
    def everybody(self):
        """each switch that can choose the source, by itself, exactly while the crossbar has it"""
        a, b = self.a, self.b; self.int_to(400000); tried = 0; always = {n for n in b.can if b.hw[n]['kind'] == 'gate' and b.hz(n) and not b.users(n)}      # Samsung leaves some gates open without a user
        for n in [x for x in self.muxes if self.below[x]]:
            for p in [p for p in b.hw[n]['parents'] if p == 'mfc_pll' or p in b.can]:
                for early in (0, 1):                                                     # the switch first and then the user, or a user who is there already
                    g = self.below[n][0]; first = b.source(n)
                    if not early and always & set(self.below[n]): continue               # without a clock (this source is off) such a block would hang with Samsung too
                    assert b.crossbar() == Speeds.mhz and not b.users('mfc_pll') and not a.users('mfc_pll'), (n, p)
                    for x in ((n, p), g)[::-1 if early else 1]: self.on(x) if x == g else self.parent(*x)
                    self.same((n, p, g)); u = b.users('mfc_pll'); assert u == a.users('mfc_pll')
                    if u: tried += 1; assert b.crossbar() == 532 and b.source_is() == Speeds.slow and b.running(), (n, p, g, b.crossbar())
                    for x in ((n, first), g)[::1 if early else -1]: self.on(x, -1) if x == g else self.parent(*x)
                    assert not b.users('mfc_pll') and b.crossbar() == Speeds.mhz, (n, p, g, b.crossbar()); self.same(n)
        print('every switch by itself while the crossbar had %d MHz: %d ways to the source tried, each user got 468 MHz and the crossbar 532 at once, until the user had left' % (Speeds.mhz, tried)); assert tried > 60
    def storage(self):
        """its 26 MHz clock comes from this source, and its driver switches it off after every access"""
        a, b = self.a, self.b; seen = []; waits = []; real = b.after, b.wait
        def after(x, old, v): real[0](x, old, v); seen.append(round(b.hz(UFS)))
        def wait(us, *_):
            real[1](us)
            if b.source_is() == Speeds.fast: assert b.locked, 'somebody could come while the source is changing'; waits.append(us)
        b.after, b.wait = after, wait
        for i in range(200):
            self.on(UFS); assert a.hz(UFS) == b.hz(UFS) == 26e6 and b.crossbar() == 532; self.on(UFS, -1); assert b.hz(UFS) == 0 and b.crossbar() == Speeds.mhz
        b.after, b.wait = real; assert set(seen) == {0, 26000000}, set(seen); self.same('storage')
        print('the storage comes and goes 200 times: always 26 MHz or nothing, the crossbar is fast again after %d us' % (sum(waits) // 200))
    def never_steady(self):
        b = self.b; b.steady = False; off = lambda: b.crossbar() == 532 and b.source_is() == Speeds.slow and not b.running()
        b.on(UFS); b.on(UFS, -1); assert off(); b.on(UFS); assert b.hz(UFS) == 26e6; b.on(UFS, -1); b.ram_to(1); b.ram_to(0); assert off(); self.later(); assert off()
        b.steady = True; self.later(); assert b.crossbar() == Speeds.mhz; print('a source that never gets steady leaves the crossbar at 532, the next check tries again')
