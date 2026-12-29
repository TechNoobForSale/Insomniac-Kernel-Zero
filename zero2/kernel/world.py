"""The clock tree of clktree.py with Samsung's drivers on top of it: INT levels, power domains and the crossbar's part of a RAM switch.

int_to(), domain() and ram_to() run the kernel's own code. Two of these worlds side by side show what a change really does.
"""
import os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import clktree, emu
from clktree import TOPC

INT_KHZ = [560000, 550000, 540000, 530000, 520000, 510000, 500000, 400000, 334000, 266000, 200000, 100000]
INT_UV = [806250, 800000, 793750, 787500, 781250, 775000, 768750, 725000, 687500, 650000, 650000, 650000]        # 400 and less as on the test phone
VPP_MHZ = [400] * 7 + [334, 266, 234, 156, 117]                              # Samsung's, one per INT level
RAM_UV = [900000, 837500, 756250, 700000] + [662500] * 9
CCORE = [532, 532, 468, 400, 334, 334, 266, 200, 167, 167, 133, 100, 100]
RAM_ROWS, RAM_OPP = 0xffffffc001543c38, 0xffffffc001543800
CALLS = 0xffffffc000843288, 0xffffffc0008433f0                               # exynos7_devfreq_mif_set_freq() sets the crossbar here
SAME, OUT = 0xffffffc00084472c, 0xffffffc0008447ec                           # exynos7_devfreq_mif_target(): compares old and new speed, and its end
# the gates that a power domain opens first, before it gets power (pm_domains-exynos7420-cal.h)
GATES = {'pd-vpp': 'top_aclk_vpp0_400 top_aclk_vpp1_400', 'pd-mfc': 'top_aclk_mfc_532', 'pd-mscl': 'top_aclk_mscl_532',
         'pd-disp': 'top_aclk_disp_400 top_sclk_decon_int_eclk top_sclk_decon_ext_eclk top_sclk_decon_vclk',
         'pd-isp0': 'aclk_isp0_isp0_590 aclk_isp0_tpu_590 aclk_isp0_trex_532', 'pd-isp1': 'aclk_isp1_isp1_468 aclk_isp1_ahb_117',
         'pd-cam0': 'aclk_cam0_csis0_690 aclk_cam0_bnsa_690 aclk_cam0_bnsb_690 aclk_cam0_bnsd_690 aclk_cam0_csis1_174 aclk_cam0_csis3_133 aclk_cam0_3aa0_690 aclk_cam0_3aa1_468 aclk_cam0_trex_532 aclk_cam0_nocp_133',
         'pd-cam1': 'aclk_cam1_sclvra_491 aclk_cam1_arm_668 aclk_cam1_busperi_334 aclk_cam1_bnscsis_133 aclk_cam1_nocp_133 aclk_cam1_trex_532 sclk_isp_spi0 sclk_isp_spi1 sclk_isp_uart'}

class World(clktree.Tree):
    def __init__(self, image, kallsyms, int_uv=INT_UV):
        super().__init__(image, kallsyms)
        S = self.sym; self.uv = {}; self.level = 1; self.power = set(); self.sent = {}
        self.known = {}
        # ---- the drivers' lists of clocks
        for at, n in ((0xffffffc001542ac0, 76), (0xffffffc001543280, 29)):
            for i in range(n):
                name = self.text(self.r64(at + 16 * i)); c = self.call('clk_get', 0, self.r64(at + 16 * i), limit=20000000)
                assert c < 1 << 64 and c >> 63 and c < (1 << 64) - 4096, name
                self.w64(at + 16 * i + 8, c); self.known[name] = c
                if at == 0xffffffc001543280: assert self.call('clk_prepare', c) == 0
        # ---- power domains
        self.pd = {}
        for i in range(21):
            n = self.text(self.r64(0xffffffc001542970 + 16 * i))
            if not n: continue
            if n not in self.pd: a = self.pd[n] = self.get(0x300); self.w64(a + 0x248, self.get(16))
            self.w64(0xffffffc001542970 + 16 * i + 8, self.pd[n])
        # ---- INT
        self.INT, self.DEV, self.DF, self.VI, self.VR = self.get(0x200), self.get(0x400), self.get(0x400), 0x11, 0x22
        for n in ('srcu_init_notifier_head', 'srcu_notifier_call_chain', 'exynos_ss_freq', '__rcu_read_lock', '__rcu_read_unlock'):
            if n in S: self.hook(n, lambda *_: 0)
        for f, v in zip(INT_KHZ, int_uv): assert self.call('opp_add', self.DEV, f, v) == 0
        for off, v in ((0, self.DEV), (8, self.DF), (0x10, self.VI), (0x18, 806250), (0x68, 560000), (0x98, S['exynos7_devfreq_int_set_freq']), (0xa0, S['exynos7_devfreq_int_set_volt'])): self.w64(self.INT + off, v)
        self.w32(self.INT + 0x60, 12); self.w32(self.INT + 0x64, 806250); self.w32(self.INT + 0x78, 1); self.w64(self.DF + 0x350, 560000)
        self.w64(0xffffffc001a36660, self.INT)
        self.hook('dev_get_drvdata', lambda d, *_: self.INT)
        self.hook('pm_qos_request_active', lambda *_: 1); self.hook('pm_qos_update_request', lambda r, v, *_: self.sent.__setitem__(r, v & 0xffffffff) or 0)
        self.hook('regulator_set_voltage', lambda r, lo, hi, *_: self.volt(r, lo & 0xffffffff)); self.hook('regulator_get_voltage', lambda r, *_: self.uv[r])
        self.uv = {self.VI: 806250, self.VR: 837500}
        # ---- RAM
        self.RAM = self.get(0x200); self.LV = [self.r64(RAM_OPP + 24 * i + 8) for i in range(13)]
        for off, v in ((0x10, self.VR), (0x18, 837500), (0x120, self.LV[1]), (0x148, S['exynos7_devfreq_mif_set_freq'])): self.w64(self.RAM + off, v)
        self.w64(0xffffffc001a36648, self.RAM)
        for i in range(13): self.w64(RAM_OPP + 24 * i + 16, RAM_UV[i])
        self.SECOND = emu.HEAP + 0xff000
        self.hook('exynos7_devfreq_mif_set_freq', self._switch); self.hook(self.SECOND, self._second)
        self.hook(OUT, lambda *_: (emu.END, ()))
        for n in ('DisablePhyCgEn', 'RestorePhyCgEn'): self.hook(n, lambda *_: 0)
        self.khz = 560000; self.set_int(400000)
    def volt(self, r, v): self.uv[r] = v; self.moved(); return 0
    def moved(self): pass
    # ---- the crossbar's two steps in exynos7_devfreq_mif_set_freq(), in Samsung's order. The rest of that function is RAM only
    def _switch(self, data, new, old, *_):
        new, old = new & 15, old & 15; assert data == self.RAM and self.RAM + 0x28 in self.own and old == self.level
        safe = 4 if old <= 4 and new <= 4 else 7; f = self.target(CALLS[0])
        if RAM_UV[new] > self.uv[self.VR]: self.volt(self.VR, RAM_UV[new])
        self.goal, self.back = new, self.u.reg_read(emu.UC_ARM64_REG_LR)
        if not (safe >= old and safe >= new): return f, (old, new)
        self.next = (safe, new); self.u.reg_write(emu.UC_ARM64_REG_LR, self.SECOND); return f, (old, safe)
    def _second(self, *_): self.u.reg_write(emu.UC_ARM64_REG_LR, self.back); return self.target(CALLS[1]), self.next
    def target(self, at): i = self.r32(at); assert i >> 26 == 0x25; i &= 0x3ffffff; return at + 4 * (i - (1 << 26 if i >> 25 else 0))
    def again(self):
        """the RAM driver's regular check, every 100 ms, when the speed stays the same"""
        lock = self.RAM + 0x28; self.own.append(lock); f = self.LV[self.level]; self.inside(SAME, f, x22=self.level, x23=f); self.own.remove(lock)
    def ram_to(self, new):
        """what exynos7_devfreq_mif_target() does"""
        if new == self.level: return
        lock = self.RAM + 0x28; self.own.append(lock); old = self.level; self.going = (old, new)
        self.inside(self.r64(self.RAM + 0x148), self.RAM, new, old)
        self.level = new; self.w64(self.RAM + 0x120, self.LV[new]); self.going = None
        self.volt(self.VR, RAM_UV[new]); self.own.remove(lock)
    going = None
    def inside(self, f, *args, **regs):
        """call() with a mutex held"""
        held, self.own[:] = list(self.own), []; real = self.hooks[self.sym['mutex_lock']]
        self.own.extend(held); keep = self.own; self.own = Held(held)
        for n, g in (('mutex_lock', lambda m, *_: self.lock(m)), ('mutex_unlock', lambda m, *_: self.unlock(m))): self.hooks[self.sym[n]] = g
        try: r = self.call(f, *args, limit=20000000, **regs)
        finally: self.own = keep
        self.hooks[self.sym['mutex_lock']] = lambda m, *_: self.lock(m); self.hooks[self.sym['mutex_unlock']] = lambda m, *_: self.unlock(m)
        return r
    def lock(self, m): assert m not in self.own, 'mutex taken twice'; self.own.append(m); return 0
    def unlock(self, m): self.own.remove(m); return 0
    # ---- INT
    def set_int(self, khz):
        a = self.get(16); self.w64(a, khz); assert self.call('exynos7_devfreq_int_target', self.DEV, a, 0, limit=50000000) == 0
        self.khz = self.r64(a); assert self.r64(self.INT + 0x68) == self.khz; self.w64(self.DF + 0x350, self.khz)
    def int_to(self, khz): self.set_int(khz)
    def gates(self, pd): return GATES[pd].split()
    def domain(self, pd, on):
        """exynos_pd_power_on_pre(), power, exynos_pd_power_on_post(), or the way back"""
        if on == (pd in self.power): return
        if on:
            for g in self.gates(pd): self.on(g)
        if pd in self.pd: self.w32(self.r64(self.pd[pd] + 0x248) + 4, 15 if on else 0)
        if on: self.call('exynos7_int_notify_power_status', self.name(pd), 1, limit=50000000)
        else:
            for g in self.gates(pd): self.on(g, -1)
        (self.power.add if on else self.power.discard)(pd)
    strings = {}
    def name(self, s):
        if (id(self), s) not in self.strings: a = self.strings[id(self), s] = self.get(64); self.u.mem_write(a, s.encode() + b'\0')
        return self.strings[id(self), s]
    def clk(self, name):
        if name not in self.known: self.known[name] = super().clk(name)
        return self.known[name]
    def crossbar(self): return self.hz('dout_aclk_ccore_532') / 1e6

class Held(list):
    """emu.call() wants no lock left over. The ones that the caller itself holds don't count"""
    def __init__(self, mine): super().__init__(mine); self.mine = len(mine)
    def __bool__(self): return len(self) > self.mine
