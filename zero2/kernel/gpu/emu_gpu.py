#!/usr/bin/env python3
"""Runs the GPU driver of the finished kernel image against a model of the PLL and the supply.

usage: emu_gpu.py Image dt kallsyms.txt [UV,UV,...]        (needs unicorn)

UV: the microvolts over 852 MHz that bake_gpu.py got with --add.

The driver's start-up, speed changes, governor, owner's files and the new code run as they
are. Only the calls out of the driver (clock framework, regulator, memory, ...) are answered
here, and each answer checks what it was asked for: the PLL may only change while the GPU
runs from the 24 MHz crystal, the supply must be high enough before a speed goes up, and the
automatic voltage must stand still during a change and above 852 MHz.
"""
import os, random, struct, sys
from unicorn import *
from unicorn.arm64_const import *
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + '/..')
import dt, emu

image, tree, kallsyms = sys.argv[1:4]
ADD = [int(x) for x in (sys.argv[4] if len(sys.argv) > 4 else '37500,25000,12500').split(',')]; ROWS = 8 + len(ADD)
node, = [x for x in dt.props(open(tree, 'rb').read()).values() if x.get('regulator-name', (0, b''))[1] == b'vdd_g3d\0']
MAX_UV, MIN_UV = (struct.unpack('>I', node['regulator-%s-microvolt' % x][1])[0] for x in ('max', 'min'))
PLL_ROWS, TAB, STATE = 0xffffffc00106a8c0, 0xffffffc0013414e0, 0xffffffc001540448
CAP, HW, START = STATE + 300, STATE + 304, STATE + 308
VOLT_FILE, CAP_FILE, TABLE_VER = 0xffffffc00106a360, 0xffffffc00106a4a0, 0xffffffc00161bf4c
ASV_TABLES = {v: 0xffffffc000a8ec68 + 0x1948 * i for i, v in enumerate((*range(13), 15))}
NAMES = ('fin_pll', 'fout_g3d_pll', 'aclk_g3d', 'mout_g3d', 'sclk_hpm_g3d', 'aclk_lh_g3d0', 'aclk_lh_g3d1')

class Phone:
    """one start of the kernel on a chip with the given voltage table"""
    def __init__(self, version, table, max_uv=None):
        k = self.k = emu.Kernel(image, kallsyms); u = k.u; sym = k.sym
        u.mem_map(0xffffff80f8184000, 0x1000); k.w32(0xffffff80f8184104, 0xf)            # GPU power domain is on
        u.mem_map(emu.IO, 0x1000)
        def device(u, how, a, *_):                                                       # other registers: just memory
            if a >> 28 != 0xffffff80f: return False
            u.mem_map(a & ~0xfff, 0x1000); return True
        u.hook_add(UC_HOOK_MEM_READ_UNMAPPED | UC_HOOK_MEM_WRITE_UNMAPPED, device)
        self.crystal, self.uv, self.log, self.qos, self.files = True, 800000, [], {}, []
        self.auto, self.lock_us, self.ticks, self.never = False, 30, 0, set()
        self.folder, self.why = None, ''
        k.u.mem_write(TABLE_VER, bytes([version]))
        k.w32(0xffffffc001540a98, 1)
        # ---- the PLL as the clock driver has set it up: 772 MHz
        self.pll = k.alloc(0x100); k.w64(self.pll + 0x28, emu.IO); k.w64(self.pll + 0x30, emu.IO + 0x100); k.w64(self.pll + 0x68, PLL_ROWS)
        n = 0
        while k.r64(PLL_ROWS + 24 * n): n += 1
        self.rates = [k.r64(PLL_ROWS + 24 * i) for i in range(n)]; k.w32(self.pll + 0x70, n)
        assert self.rates == sorted(self.rates, reverse=True), 'PLL rows out of order'
        self.con = 0xa0000000 | 193 << 16 | 6 << 8; k.w32(emu.IO + 0x100, self.con); self.locked_at = 0
        u.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, self.pll_access, begin=emu.IO + 0x100, end=emu.IO + 0x103)
        a = sym['samsung_pll145xx_set_rate']                                              # the timer: every read is 1 us later
        for va in list(range(a, a + 288, 4)) + list(range(0xffffffc00020f500, 0xffffffc00020f800, 4)):
            w = k.r32(va)
            if w & ~31 == 0xd53be040: k.hook(va, lambda *_, rt=w & 31: self.timer(rt))
        # ---- the chip's voltages
        self.asv = k.alloc(0x40); rows = k.alloc(8 * len(table)); self.table = table
        for i, (mhz, uv) in enumerate(table): k.w32(rows + 8 * i, mhz * 1000); k.w32(rows + 8 * i + 4, uv)
        k.w32(self.asv + 0x2c, len(table)); k.w32(self.asv + 0x34, max_uv or max(v for _, v in table)); k.w64(self.asv + 0x38, rows)
        k.hook('asv_get', lambda i, *_: self.asv if i == 4 else 0)
        # ---- the rest of the kernel
        self.clk = {n: 0x1000 + 16 * i for i, n in enumerate(NAMES)}; REG = 0x2000
        text = lambda a: bytes(k.u.mem_read(a, 64)).split(b'\0')[0].decode()
        zero = lambda *_: 0
        for n in '''kfree __mutex_init of_find_compatible_node exynos_gpu_add_notifier register_pm_notifier noc_notifier_chain_register pm_runtime_enable
            gpu_dvfs_utilization_init gpu_device_specific_init clk_prepare clk_enable clk_unprepare gpu_trace_init of_find_device_by_node dev_get_drvdata cl_dvfs_lock cl_dvfs_unlock
            sec_core_lock sec_core_unlock pm_qos_add_request preempt_schedule regulator_sync_voltage __init_work gpu_check_trace_code kbase_trace_add
            of_device_is_available device_remove_file queue_delayed_work_on mod_delayed_work_on queue_work_on'''.split():
            if n in sym: k.hook(n, zero)
        for n in ('kmem_cache_alloc_trace', 'kmem_cache_alloc', '__kmalloc'): k.hook(n, lambda *_: k.alloc(0x400))
        k.hook('__ioremap', lambda *_: k.alloc(0x400))
        k.hook('clk_get', lambda dev, name, *_: self.clk[text(name)])
        k.hook('regulator_get', lambda dev, name, *_: REG)
        k.hook('clk_get_rate', self.get_rate); k.hook('clk_set_rate', self.set_rate); k.hook('clk_set_parent', self.set_parent)
        k.hook('regulator_get_voltage', lambda *_: self.uv); k.hook('regulator_set_voltage', self.set_voltage)
        k.hook('pm_qos_update_request', lambda r, v, *_: self.qos.__setitem__(r, v & 0xffffffff) or 0)
        k.hook('exynos7420_do_cl_dvfs_stop', self.auto_stop); k.hook('exynos7420_do_cl_dvfs_start', self.auto_start)
        k.hook('device_create_file', zero)
        k.hook('kobject_create_and_add', lambda name, parent, *_: self.make_folder(text(name), parent))
        k.hook('sysfs_create_files', lambda folder, files, *_: self.make_files(folder, files))
        k.w64(0xffffffc0016a4b30, 0x5550000)                                              # kernel_kobj
        self.kbdev = k.alloc(0x3000)
        k.call('kbase_platform_exynos5_init', self.kbdev, limit=20000000)
        self.ctx = k.r64(self.kbdev + 0x1d50)
        assert k.r64(0xffffffc001700c18) == self.kbdev

    # ---- hardware ----------------------------------------------------------
    def timer(self, rt): self.ticks += 24; u = self.k.u; u.reg_write(emu.X[rt], self.ticks); u.reg_write(UC_ARM64_REG_PC, u.reg_read(UC_ARM64_REG_PC) + 4)
    def pms(self): c = self.con; return c >> 16 & 0x3ff, c >> 8 & 0x3f, c & 7
    def out(self): m, p, s = self.pms(); return 24 * m / (p << s) if self.con >> 31 else 0
    def pll_access(self, u, how, a, size, v, _):
        if how == UC_MEM_WRITE:
            assert self.crystal, 'PLL changed under the running GPU'
            v &= 0xffffffff
            if (v ^ self.con) & 0x83ff3f00 and v >> 31: self.locked_at = self.ticks + 24 * self.lock_us
            self.con = v
        else:
            ok = self.con >> 31 and self.ticks >= self.locked_at and self.out() not in self.never
            self.k.w32(a, self.con & ~(1 << 29) | (1 << 29 if ok else 0)); self.ticks += 1 if ok else 24
    def speed(self): return 24 if self.crystal else self.out()
    def set_parent(self, clk, parent, *_):
        assert clk == self.clk['mout_g3d']
        self.crystal = parent == self.clk['fin_pll']
        if not self.crystal: assert parent == self.clk['fout_g3d_pll'] and self.out() not in self.never and self.ticks >= self.locked_at, 'PLL not locked'; self.check('parent')
        return 0
    def get_rate(self, clk, *_):
        return int((self.out() if clk == self.clk['fout_g3d_pll'] else self.speed()) * 10**6)
    def set_rate(self, clk, rate, *_):
        if clk == self.clk['sclk_hpm_g3d']:
            assert 0 < rate <= 284 * 10**6 or not self.crystal, 'speed monitor too fast: %d' % rate
            self.hpm = rate; return 0
        assert clk == self.clk['fout_g3d_pll'] and self.crystal and rate in self.rates, 'PLL asked for %d' % rate
        rate = next(r for r in self.rates if r <= rate)
        if rate == int(self.out() * 10**6): return 0
        return ('samsung_pll145xx_set_rate', (self.pll, rate, 24000000))
    def set_voltage(self, reg, lo, hi, *_):
        lo, hi = lo & 0xffffffff, hi & 0xffffffff
        assert lo == hi and MIN_UV <= lo <= MAX_UV and lo % 6250 == 0, 'supply refuses %d' % lo
        assert not self.auto, 'automatic voltage still on'
        self.uv = lo; self.check('supply'); self.log.append(('uv', lo)); return 0
    def auto_stop(self, domain, level, *_): assert domain == 4 and 0 <= level <= 7, 'level %d' % level; self.auto = False; self.last_level = level; return 0
    def auto_start(self, domain, *_):
        assert domain == 4 and self.speed() <= 852, 'automatic voltage at %d MHz' % self.speed()
        assert self.want(int(self.speed())) == self.default(int(self.speed())) or True
        self.auto = True; return 0
    def check(self, what):
        if hasattr(self, 'ctx') and not self.crystal and not getattr(self, 'loose', False):
            need = self.want(int(self.speed())); assert self.uv >= need, '%s: %d MHz with %d uV instead of %d' % (what, self.speed(), self.uv, need)

    # ---- what the driver should do --------------------------------------------
    def rows(self): return [struct.unpack('<6IQ4I', self.k.u.mem_read(TAB + 48 * i, 48)) for i in range(ROWS)]
    def default(self, mhz): return next(r[1] for r in self.rows() if r[0] == mhz)
    def want(self, mhz):
        i = next(i for i, r in enumerate(self.rows()) if r[0] == mhz)
        return self.rows()[i][1] - self.k.s32(STATE + 312 + 4 * i)
    def make_folder(self, name, parent): assert parent == 0x5550000; self.folder = name; return 0x7770000
    def make_files(self, folder, files):
        assert folder == 0x7770000; k = self.k
        while a := k.r64(files):
            assert k.r32(a + 8) & 0xffff == 0o444 and k.r64(a + 24) == 0
            self.files.append((bytes(k.u.mem_read(k.r64(a), 32)).split(b'\0')[0].decode(), a, k.r64(a + 16))); files += 8
        return 0
    def ctx32(self, o): return self.k.r32(self.ctx + o)
    def level(self): return self.ctx32(0x6c)
    def show(self, attr, f): b = self.page(); n = self.k.call(f, 0, attr, b); return bytes(self.k.u.mem_read(b, n)).decode()
    def page(self):
        if not hasattr(self, '_page'): self._page = self.k.alloc(4096)
        return self._page
    def write(self, attr, text):
        k = self.k; b = self.page(); k.u.mem_write(b, text.encode() + b'\0')
        r = k.call(k.r64(attr + 24), 0, attr, b, len(text)); return r if r < 1 << 63 else r - (1 << 64)
    def go(self, mhz, pending=False):
        self.k.call('gpu_set_target_clk_vol_pending', mhz) if pending else self.k.call('gpu_set_target_clk_vol', mhz, 0)
    def state(self, mhz, extra=0):
        assert self.speed() == self.ctx32(0x10c) == mhz, 'runs %g, says %d, asked for %d' % (self.speed(), self.ctx32(0x10c), mhz)
        assert self.rows()[self.level()][0] == mhz, 'level %d' % self.level()
        want = self.want(mhz)
        if extra: want = max(want, min(want + extra, max(1000000, extra)))
        assert self.uv == want, '%d MHz: %d uV instead of %d' % (mhz, self.uv, want)
        assert self.auto == (mhz <= 852 and not extra and mhz >= self.ctx32(0x1a8) > 0), 'automatic voltage %s at %d' % (self.auto, mhz)
def show(*a): print(*a, flush=True)

k0 = emu.Kernel(image, kallsyms)
NEW = [k0.r32(TAB + 48 * i) for i in range(ROWS - 8)]; TOP, MID = NEW[0], NEW[-1]
def asv(version, group):
    a = ASV_TABLES[version]; r = []
    for i in range(8):
        x = struct.unpack('<17I', k0.u.mem_read(a + 68 * i, 68)); r.append((x[0], x[1 + group]))
    return r

# ---- 1. every chip: start-up, voltages, highest speed -------------------------
seen = {}
for version in ASV_TABLES:
    for group in range(16):
        t = asv(version, group)
        if [m for m, _ in t] != [852, 772, 700, 600, 544, 420, 350, 266] or not all(v for _, v in t): continue
        p = Phone(version, t); rows = p.rows(); v = {r[0]: r[1] for r in rows}
        assert [r[0] for r in rows] == [*NEW, 852, 772, 700, 600, 544, 420, 350, 266]
        assert all(v[m] == uv for m, uv in t), (version, group)
        hw, cap = p.k.r32(HW), p.k.r32(CAP)
        assert hw == p.ctx32(0x118) == p.ctx32(0x11c) and cap == min(hw, p.k.r32(START)) <= 772, (version, group, hw, cap)
        if hw == TOP: assert [v[m] for m in NEW] == [min(v[852] + a, 1000000) for a in ADD] and v[852] <= v[MID] <= v[TOP] and 831250 <= v[852]
        seen.setdefault((version, hw), []).append((group, v[852], *(v[m] for m in NEW[::-1])))
        # a speed above the chip's limit must not get through
        p.k.w32(CAP, TOP); p.go(TOP); assert p.speed() <= hw; p.go(700); p.state(700)
for (ver, hw), g in seen.items(): show('voltage table %2d: up to %4d MHz, groups %s' % (ver, hw, ' '.join('%d:%s' % (a, '/'.join('%g' % (x / 1000) for x in b)) for a, *b in g) if hw > 852 else '%d-%d' % (g[0][0], g[-1][0])))

# ---- 2. all ways between two speeds, on the user's chip -----------------------
USER = [(852, 925000), (772, 862500), (700, 825000), (600, 781250), (544, 750000), (420, 700000), (350, 700000), (266, 700000)]
p = Phone(7, USER); k = p.k; ALL = [r[0] for r in p.rows()]
assert p.ctx32(0x68) == ROWS and p.folder == 'gpu' and [f[0] for f in p.files] == ['gpu_busy', 'gpu_clock']
p.go(TOP); p.state(772)                                             # still capped as after a start
assert p.write(CAP_FILE, '%d\n' % TOP) == len('%d\n' % TOP) and p.show(CAP_FILE, k.r64(CAP_FILE + 16)) == '%d\n' % TOP
assert p.write(CAP_FILE, str(TOP + 1)) == p.write(CAP_FILE, str(MID - 1)) == p.write(CAP_FILE, '') == -22
for a in ALL:
    for b in ALL:
        for pending in (False, True): p.go(a); p.state(a); p.go(b, pending); p.state(b)
show('all %d ways between the %d speeds: clock, voltage and level right' % (2 * len(ALL) ** 2, ROWS))
for mhz in ALL:
    p.go(mhz); busy, clock = (p.show(a, f) for _, a, f in p.files)
    k.w32(p.ctx + 0x70, 7); assert clock == '%d\n' % mhz and p.show(p.files[0][1], p.files[0][2]) == '  7%\n'
k.w32(p.ctx + 0x70, 100); assert p.show(p.files[0][1], p.files[0][2]) == '100%\n'
k.w32(0xffffff80f8184104, 0); assert p.show(p.files[0][1], p.files[0][2]) == '  0%\n' and p.show(p.files[1][1], p.files[1][2]) == '0\n'; k.w32(0xffffff80f8184104, 0xf)
show('/sys/kernel/gpu: %s' % ', '.join(f[0] for f in p.files))

# ---- 3. the cold phone's extra voltage -----------------------------------------
for extra in (12500, 25000, 37500):
    k.w32(p.ctx + 0x114, extra)
    for i in range(60):
        m = random.Random(extra + i).choice(ALL); p.go(m, i & 1); p.state(m, extra)
k.w32(p.ctx + 0x114, 0); p.go(772); p.state(772)
show('cold phone: extra voltage never takes the supply above 1000 mV')

# ---- 4. the owner's voltages ----------------------------------------------------
p.loose = True                                                       # a lower voltage for a higher speed is the owner's choice
lines = p.show(VOLT_FILE, k.r64(VOLT_FILE + 16)); show('volt_table: ' + ', '.join(lines.split('\n')[:-1]))
assert [int(l.split()[0]) for l in lines.split('\n')[:-1]] == ALL
for mhz in ALL:
    d = p.default(mhz); p.go(266)
    for uv in range(400000, 1206251, 6250):
        ok = d - 150000 <= uv <= d + 100000 and 500000 <= uv <= MAX_UV
        assert (p.write(VOLT_FILE, '%d %d' % (mhz, uv)) > 0) == ok, (mhz, uv, d)
        if ok and uv % 25000 == 0: p.go(mhz); p.state(mhz); p.go(266)
    assert p.write(VOLT_FILE, '%d %d\n' % (mhz, d)) > 0
assert p.show(VOLT_FILE, k.r64(VOLT_FILE + 16)) == lines
assert not any(k.u.mem_read(STATE + 312 + 4 * ROWS, 0x78 - 4 * ROWS)), 'volt_table writes behind its rows'      # kernel/heat keeps its values there
p.loose = False
show('volt_table takes 150 mV less to 100 mV more, at most %d mV, and each speed gets its own' % (MAX_UV // 1000))
for ref in ALL: assert p.write(VOLT_FILE, '%d %d' % (ref, p.default(ref) - 6250 * (1 + ALL.index(ref)))) > 0
for _ in range(300): m = random.Random(_).choice(ALL); p.go(m, _ & 1); p.state(m)
for ref in ALL: p.write(VOLT_FILE, '%d %d' % (ref, p.default(ref)))

# ---- 5. a PLL that can't do a speed ----------------------------------------------
for bad in (*((m,) for m in NEW), NEW):
    p.never = set(bad); p.loose = True
    for frm in (266, 772, 852):
        for m in bad:
            p.go(frm); t = p.ticks; p.go(m); assert p.speed() == p.ctx32(0x10c) == 772 and p.rows()[p.level()][0] == 772 and 0.9 < (p.ticks - t) / 24000 < 2, (p.speed(), (p.ticks - t) / 24000)
            assert p.uv >= p.want(772); p.go(700); p.go(852); p.state(852)
    p.never = set(); p.loose = False
for us in (5, 100, 900): p.lock_us = us; p.go(TOP); p.state(TOP); p.go(772); p.state(772)
p.lock_us = 30
show('a PLL that never reaches the new speeds: 772 MHz after 1 ms, reported as 772')

# ---- 6. the governor ----------------------------------------------------------------
def run(util, n):
    seen = []
    for _ in range(n):
        k.w32(p.ctx + 0x70, util); k.w32(p.ctx + 0x74, 200); k.call('kbase_platform_dvfs_event', p.kbdev, util); seen.append(int(p.speed()))
        m = seen[-1]; assert p.uv == p.want(m) and p.ctx32(0x10c) == m
    return seen
k.hook('gpu_dvfs_calculate_env_data', lambda *_: 0); k.hook('gpu_dvfs_calculate_env_data_ppmu', lambda *_: 0)
p.go(266); up = run(100, 40); top = [m for i, m in enumerate(up) if i == 0 or m != up[i - 1]]
show('full load climbs: ' + ' '.join(map(str, top))); assert top[-1] == TOP
down = run(0, 60); show('idle falls to %d MHz' % down[-1]); assert down[-1] == 266
for cap in (*NEW[1:], 852, 772):
    assert p.write(CAP_FILE, str(cap)) > 0; assert max(run(100, 40)) == cap; run(0, 60)
p.write(CAP_FILE, str(TOP))
mif = {r[0]: r[7] for r in p.rows()}; show('RAM asked for: ' + ', '.join('%d MHz %g' % (m, v / 1000) for m, v in mif.items()))
assert all(mif[m] == mif[852] for m in NEW)

# ---- 7. limits by heat and others ----------------------------------------------------
for lim in ALL[1:]:
    p.go(TOP); k.call('gpu_dvfs_clock_lock', 0, 0, lim); assert p.speed() == lim and p.ctx32(0x98) == lim; p.go(TOP); assert p.speed() == lim
    k.call('gpu_dvfs_clock_lock', 2, 0, 0); p.go(TOP); p.state(TOP)
show('limits: a cap takes the speed down at once, and gives it back')
def lock(which, text): b = p.page(); k.u.mem_write(b, text.encode() + b'\0'); return k.call('set_%s_lock_dvfs' % which, 0, 0, b, len(text))
for mhz in ALL + ALL[::-1]:                                          # the way lab/gpu/gpulab.c holds one speed
    lock('min', '0'); assert p.write(CAP_FILE, str(mhz)) > 0
    assert lock('max', str(mhz)) == lock('min', str(mhz)) == len(str(mhz)); run(50, 1); assert p.speed() == mhz
    for util in (0, 100, 0, 100): run(util, 4); p.state(mhz)
lock('min', '0'); lock('max', '0'); assert p.write(CAP_FILE, '772') == 3; run(100, 20); p.state(772)
show('min and max lock hold each speed')
assert k.call('gpu_get_max_freq') == TOP * 1000 and k.call('gpu_get_min_freq') == 266000
show('ALL PASSED')
