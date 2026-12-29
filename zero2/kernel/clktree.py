"""The complete clock tree of the Exynos 7420, set up by the kernel image's own exynos7420_clk_init() in the emulator (emu.py).

The registers are plain memory with the few reactions that the clock code waits for. hz(name) works out from the registers, not from
the kernel's books, what really arrives at a clock: a closed gate gives 0, an open switch without a PLL behind it 24 MHz.
after() is called with every write to a clock register, so a test can check them all.
"""
import os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import emu

IO, SIZE = 0xffffff80f8100000, 0x100000
TOPC = 0xffffff80f8100000
ON, LOCK = 1 << 31, 1 << 29
CON = {'bus0_pll': 0x110, 'bus1_pll': 0x120, 'cci_pll': 0x100, 'mfc_pll': 0x130}
MUX = {'bus0_pll': 0, 'bus1_pll': 4, 'cci_pll': 8, 'mfc_pll': 12}
STOCK = {'bus0_pll': (200, 3, 0), 'bus1_pll': (167, 6, 0), 'cci_pll': (133, 6, 0), 'mfc_pll': (234, 6, 1)}

class Tree(emu.Kernel):
    def __init__(self, image, kallsyms):
        super().__init__(image, kallsyms)
        u = self.u
        u.mem_map(IO, SIZE)
        self.now, self.locked, self.steady, self.cons = 0, [], True, {}
        self.TASK = self.alloc(0x100)
        for a in range(emu.STACK, emu.STACK + 0x10000, 0x4000): self.w64(a + 8, (1 << 64) - 1); self.w64(a + 16, self.TASK)     # thread_info
        # ---- memory and locks
        big = self.big = 0xffffffc040000000; u.mem_map(big, 0x400000)
        def get(n): a = self.big; self.big += n + 15 & ~15; assert self.big < big + 0x400000; return a
        self.get = get
        self.hook('__kmalloc', lambda n, *_: get(n)); self.hook('__kmalloc_track_caller', lambda n, *_: get(n))
        self.hook('kmem_cache_alloc_trace', lambda c, f, n, *_: get(n)); self.hook('kfree', lambda *_: 0)
        def spin(on):
            def f(l, *_):
                if on: assert l not in self.locked, 'spinlock taken twice'; self.locked.append(l)
                else: self.locked.remove(l)
                return 0
            return f
        self.hook('_raw_spin_lock_irqsave', spin(True)); self.hook('_raw_spin_unlock_irqrestore', lambda l, *_: spin(False)(l))
        self.hook('_raw_spin_lock', spin(True)); self.hook('_raw_spin_unlock', spin(False))
        self.hook('_raw_spin_trylock', lambda l, *_: 0 if l in self.locked else self.locked.append(l) or 1)
        self.hook('mutex_trylock', lambda m, *_: 0 if m in self.own else self.own.append(m) or 1)
        self.said = []
        self.hook('printk', lambda f, *a: self.said.append(self.text(f)) or 0)
        for n in ('warn_slowpath_null', 'warn_slowpath_fmt'): self.hook(n, lambda *a: (_ for _ in ()).throw(AssertionError('the kernel warns at ' + self.where(self.u.reg_read(emu.UC_ARM64_REG_LR)))))
        for n in ('register_syscore_ops', 'of_clk_add_provider', 'of_find_matching_node_and_match', 'exynos_ss_clk', 'exynos_ss_regulator'):
            if n in self.sym: self.hook(n, lambda *_: 0)
        self.wait = lambda us: None
        self.hook('__udelay', lambda us, *_: self.pause(us)); self.hook('__const_udelay', lambda x, *_: self.pause(x / 4295))
        # ---- registers: Samsung's four PLLs in CMU_TOPC, the others from their tables
        self.ok = False
        self.lists, self.hw = {}, {}
        for n in ('fixed_rate', 'fixed_factor', 'comp_pll', 'comp_mux', 'comp_divider', 'usermux', 'gate'):
            self.hook('samsung_register_' + n, (lambda n: lambda l, c, *_: self.read(n, l, c))(n))
        # the switches CMU_TOPC, as read from the phone on 29 December 2026: crossbar CCI, INT 400
        for off, v in ((0x200, 0x00020101), (0x208, 0x00008802), (0x600, 0)): self.w32(TOPC + off, v)
        self.preset = ('mout_bus0_pll_top0', 'mout_bus0_pll_top1')                             # 800 MHz: with 1600 Samsung's own changes would be too fast on the way
        self.cons = {}
        u.hook_add(emu.UC_HOOK_MEM_WRITE, self._write, begin=IO, end=IO + SIZE - 1); u.hook_add(emu.UC_HOOK_MEM_READ, self._read, begin=IO, end=IO + SIZE - 1)
        self.call('exynos7420_clk_init', self.alloc(0x100), limit=200000000)
        bad = [s for s in self.said if 'fail' in s or 'could not' in s]; assert not bad, bad[:3]
        self.cons = {h['con']: h for h in self.hw.values() if h['kind'] == 'comp_pll' and IO <= h['con'] < IO + SIZE}
        if 'clk_disable_unused' in self.sym: self.call('clk_disable_unused', limit=200000000)
        self.ok = True
    # ---- the tables the kernel registers its clocks from
    def text(self, a): return bytes(self.u.mem_read(a, 200)).split(b'\0')[0].decode() if a else None
    def read(self, kind, l, n):
        size = dict(fixed_rate=40, fixed_factor=48, comp_pll=136, comp_mux=104, comp_divider=96, usermux=64, gate=48)[kind]
        r64, r32, t = self.r64, self.r32, self.text
        for a in range(l, l + n * size, size):
            if kind == 'fixed_rate':
                if t(r64(a + 8)) == 'fin_pll': self.w64(a + 32, 24000000)                          # from the device tree on the phone
                h = dict(name=t(r64(a + 8)), rate=r64(a + 32))
            elif kind == 'fixed_factor': h = dict(name=t(r64(a + 8)), parents=[t(r64(a + 16))], mult=r64(a + 24), div=r64(a + 32))
            elif kind == 'comp_pll':
                h = dict(name=t(r64(a + 24)), parents=['fin_pll'], con=r64(a + 48), sel=r64(a + 72), bit=r32(a + 80), stat=(r64(a + 88), r32(a + 96)), at=a)
                rate = r64(a + 104)
                m, p, s = STOCK.get(h['name']) or ((r32(rate + 12), r32(rate + 8), r32(rate + 16)) if rate else (100, 3, 1))
                on = 0 if h['name'] in ('mfc_pll', 'bus1_pll') else ON | LOCK
                self.w32(h['con'], on | m << 16 | p << 8 | s)
                v = self.r32(h['sel']); self.w32(h['sel'], v | 1 << h['bit'] if on else v & ~(1 << h['bit']))
            elif kind == 'comp_mux': h = dict(name=t(r64(a + 24)), parents=[t(r64(r64(a + 32) + 8 * i)) for i in range(r32(a + 40))], sel=r64(a + 48), bit=r32(a + 56), width=r32(a + 60), stat=(r64(a + 64), r32(a + 72)))
            elif kind == 'comp_divider': h = dict(name=t(r64(a + 24)), parents=[t(r64(a + 32))], rate=r64(a + 40), bit=r32(a + 48), width=r32(a + 52))
            elif kind == 'usermux': h = dict(name=t(r64(a + 8)), parents=[t(r64(a + 16))], sel=r64(a + 24), bit=self.r(a + 32, 'B'), stat=(r64(a + 40), self.r(a + 48, 'B')))
            else: h = dict(name=t(r64(a + 8)), parents=[t(r64(a + 16))], reg=r64(a + 24), bit=self.r(a + 32, 'B'), flag=r32(a + 36))
            h['kind'] = kind; self.hw[h['name']] = h
            if kind == 'gate' and IO <= h['reg'] < IO + SIZE: self.w32(h['reg'], self.r32(h['reg']) | 1 << h['bit'])       # all open, clk_disable_unused() closes most of them
            if h['name'] in self.preset: self.w32(h['sel'], self.r32(h['sel']) | 1 << h['bit'])
        return None
    # ---- the hardware
    def pause(self, us): self.now += us; self.wait(us); return 0
    def lockbit(self, h):
        """the lock bit belongs to the hardware, 40 us after the PLL was switched on. Samsung's code writes back what it has read"""
        v = super().r32(h['con']); w = v & ~LOCK | (LOCK if v & ON and self.now >= h.get('ready', 0) and (self.steady or not h.get('ready')) else 0)
        if v != w: self.u.mem_write(h['con'], struct.pack('<I', w))
    def r32(self, a):
        if a in self.cons: self.lockbit(self.cons[a])
        return super().r32(a)
    def _read(self, u, _, a, size, v, __):
        if a in self.cons: self.lockbit(self.cons[a])
    def _write(self, u, _, a, size, v, __):
        assert size == 4; v &= 0xffffffff; old = self.r32(a)
        if a & 0xf00 == 0x200: u.mem_write(a + 0x200, struct.pack('<I', v))                      # the status of the switches follows at once
        if a in self.cons:
            h = self.cons[a]
            if (old ^ v) & 0x3ff3f07: assert not old & ON and not v & ON, '%s changes its speed while it runs' % h['name']
            if v & ON and not old & ON: h['ready'] = self.now + 40
        u.mem_write(a, struct.pack('<I', v))                                                    # the hook comes before the write itself
        if self.ok and old != v: self.after(a, old, v)
    def after(self, a, old, v): pass
    def pll(self, name):
        h = self.hw[name]; v = self.r32(h['con']); m, p, s = v >> 16 & 1023, v >> 8 & 63, v & 7
        if not self.r32(h['sel']) >> h['bit'] & 1: return 24e6
        return 24e6 * m / p / 2 ** s if v & ON else 0
    def source(self, name):
        """what the hardware takes, one step up. None: nothing comes through"""
        h = self.hw[name]; k = h['kind']
        if k == 'comp_mux':
            i = self.r32(h['sel']) >> h['bit'] & (1 << h['width']) - 1
            return h['parents'][i] if i < len(h['parents']) else None
        if k == 'usermux': return h['parents'][0] if self.r32(h['sel']) >> h['bit'] & 1 else 'fin_pll'
        if k == 'gate': return h['parents'][0] if self.r32(h['reg']) >> h['bit'] & 1 else None
        return h['parents'][0] if h.get('parents') else None
    def hz(self, name):
        if name not in self.hw: return 0                                                       # a clock from outside the chip that nobody has registered
        h = self.hw[name]; k = h['kind']
        if k == 'fixed_rate': return h['rate']
        if k == 'comp_pll': return self.pll(name)
        p = self.source(name); f = self.hz(p) if p else 0
        if k == 'fixed_factor': return f * h['mult'] / h['div']
        if k == 'comp_divider': return f / ((self.r32(h['rate']) >> h['bit'] & (1 << h['width']) - 1) + 1)
        return f
    def origin(self, name):
        """the names on the way up to the clock's PLL or crystal, by the registers"""
        way = [name]
        while name in self.hw and self.hw[name]['kind'] not in ('comp_pll', 'fixed_rate'): name = self.source(name); way.append(name)
        return way
    def clk(self, name):
        a = self.get(64); self.u.mem_write(a, name.encode() + b'\0'); c = self.call('__clk_lookup', a, limit=20000000); assert c, name; return c
    def on(self, name, by=1):
        c = self.clk(name)
        if by > 0: assert self.call('clk_prepare', c) == 0 and self.call('clk_enable', c) == 0
        else: self.call('clk_disable', c); self.call('clk_unprepare', c)
    def users(self, name): return self.r32(self.clk(name) + 0x50)
