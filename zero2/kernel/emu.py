"""A small emulator for functions of the kernel image (needs unicorn). Used by heat/emu_heat.py and gpu/emu_gpu.py.

The kernel's code runs as it is. hook(name, f) replaces a function: f gets the first eight
arguments and returns its result, None to let the real one run after all, or (address, arguments)
to run another one in its place.
"""
import struct
from unicorn import *
from unicorn.arm64_const import *

BASE = 0xffffffc000205000
HEAP, STACK, END = 0xffffffc010000000, 0xffffffc020000000, 0xffffffc030000000
IO = 0xffffff8000000000
X = [UC_ARM64_REG_X0 + i for i in range(29)]
M64 = (1 << 64) - 1

class Kernel:
    def __init__(self, image, kallsyms):
        self.sym = {}
        for l in open(kallsyms):
            a, _, n = l.split()[:3]
            self.sym.setdefault(n, int(a, 16))
        self.names = sorted((a, n) for n, a in self.sym.items())
        u = self.u = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        u.reg_write(UC_ARM64_REG_CPACR_EL1, 3 << 20)
        u.mem_map(0xffffffc000200000, 0x1a00000); u.mem_write(BASE, open(image, 'rb').read())
        u.mem_map(HEAP, 0x100000); u.mem_map(STACK, 0x10000); u.mem_map(END, 0x1000)
        self.heap, self.hooks = HEAP + 0x100, {}
        quiet = 'printk dev_warn dev_err exynos_ss_printk _raw_spin_lock_irqsave _raw_spin_unlock_irqrestore _raw_spin_lock _raw_spin_unlock kbasep_trace_add exynos_ss_clockevent cpufreq_cpu_put'
        for n in quiet.split():
            if n in self.sym: self.hook(n, lambda *a: 0)
        self.own = []                                                # mutexes held
        def lock(m, *_): assert m not in self.own, 'mutex taken twice'; self.own.append(m); return 0
        def unlock(m, *_): self.own.remove(m); return 0
        self.hook('mutex_lock', lock); self.hook('mutex_unlock', unlock)
    def r(self, a, f): return struct.unpack('<' + f, self.u.mem_read(a, struct.calcsize('<' + f)))[0]
    def w(self, a, v, f): self.u.mem_write(a, struct.pack('<' + f, v))
    def r64(self, a): return self.r(a, 'Q')
    def r32(self, a): return self.r(a, 'I')
    def s32(self, a): return self.r(a, 'i')
    def w64(self, a, v): self.w(a, v & M64, 'Q')
    def w32(self, a, v): self.w(a, v & 0xffffffff, 'I')
    def alloc(self, n): a = self.heap; self.heap += n + 15 & ~15; return a
    def addr(self, x): return self.sym[x] if isinstance(x, str) else x
    def hook(self, f, g):
        a = self.addr(f)
        if a not in self.hooks: self.u.hook_add(UC_HOOK_CODE, self._hit, begin=a, end=a)
        self.hooks[a] = g
    def _hit(self, u, a, size, _):
        try: v = self.hooks[a](*[u.reg_read(x) for x in X[:8]])
        except Exception as e: self.error = e; u.emu_stop(); return
        if v is None: return
        if isinstance(v, tuple):
            for i, x in enumerate(v[1]): u.reg_write(X[i], x & M64)
            u.reg_write(UC_ARM64_REG_PC, self.addr(v[0])); return
        u.reg_write(X[0], int(v) & M64); u.reg_write(UC_ARM64_REG_PC, u.reg_read(UC_ARM64_REG_LR))
    def callers(self):                                               # from the saved frame pointers
        fp = self.u.reg_read(UC_ARM64_REG_X29)
        while STACK < fp < STACK + 0xf000: yield self.where(self.r64(fp + 8)); fp = self.r64(fp)
    def where(self, a):
        n = [x for x in self.names if x[0] <= a]
        return '%#x (%s+%#x)' % (a, n[-1][1], a - n[-1][0]) if n else hex(a)
    def call(self, f, *args, limit=2000000, **regs):
        u = self.u; self.error = None
        for i, a in enumerate(args): u.reg_write(X[i], a & M64)
        for n, v in regs.items(): u.reg_write(X[int(n[1:])], v & M64)
        keep = [0x1000 + i for i in range(10)]
        for i in range(19, 29):
            if 'x%d' % i not in regs: u.reg_write(X[i], keep[i - 19])
        u.reg_write(UC_ARM64_REG_SP, STACK + 0xf000); u.reg_write(UC_ARM64_REG_LR, END)
        try: u.emu_start(self.addr(f), END, count=limit)
        except UcError as e: raise SystemExit('%s at %s, called from %s' % (e, self.where(u.reg_read(UC_ARM64_REG_PC)), ', '.join([self.where(u.reg_read(UC_ARM64_REG_LR)), *self.callers()])))
        if self.error: raise self.error
        assert u.reg_read(UC_ARM64_REG_PC) == END, 'stuck at ' + self.where(u.reg_read(UC_ARM64_REG_PC))
        assert u.reg_read(UC_ARM64_REG_SP) == STACK + 0xf000 and all('x%d' % i in regs or u.reg_read(X[i]) == keep[i - 19] for i in range(19, 29)), 'registers not restored'
        assert not self.own, 'lock still held'
        return u.reg_read(X[0])
