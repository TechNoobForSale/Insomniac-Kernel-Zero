#!/usr/bin/env python3
"""Runs crossbar.ko in the emulator on the kernel's complete clock tree, next to a second kernel without the module.

usage: test_crossbar.py Image kallsyms.txt crossbar.ko [steps [seed [MHz [Image.crossbar]]]]      (needs unicorn, pyelftools)

Image.crossbar is a kernel from mif/bake_crossbar.py with the same MHz: there the module may only measure.
The tests that every way to 600 MHz has to pass are in kernel/phones.py. Here is the loading of a module, and what only the module does.
"""
import os, random, re, sys
from elftools.elf.elffile import ELFFile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + '/../../kernel')
import emu, phones
from phones import CON, INT_KHZ, INT_UV, PMS, SEL, Speeds, TOPC, UFS

image, kallsyms, ko = sys.argv[1:4]; STEPS = int(sys.argv[4]) if len(sys.argv) > 4 else 400
SEED = int(sys.argv[5]) if len(sys.argv) > 5 else 600; MHZ = int(sys.argv[6]) if len(sys.argv) > 6 else 600; GO = '%d\n' % MHZ
MOD = 0xffffffbffc000000

# ---- load the module: everything it needs from the kernel is the real function, or its stand-in below ----
class Module:
    def __init__(self, k):
        self.k = k; u = k.u; u.mem_map(MOD, 0x20000); elf = ELFFile(open(ko, 'rb')); secs = list(elf.iter_sections()); at, p = {}, MOD
        for i, s in enumerate(secs):
            if s['sh_flags'] & 2 and s['sh_size']: at[i] = p; u.mem_write(p, s.data() if s['sh_type'] != 'SHT_NOBITS' else bytes(s['sh_size'])); p = p + s['sh_size'] + 0xfff & ~0xfff
        tab = elf.get_section_by_name('.symtab'); self.at = {y.name: at[y['st_shndx']] + y['st_value'] for y in tab.iter_symbols() if y['st_shndx'] in at}
        def value(i):
            y = tab.get_symbol(i); return at[y['st_shndx']] + y['st_value'] if y['st_shndx'] != 'SHN_UNDEF' else k.sym[y.name]
        for s in secs:
            if s['sh_type'] != 'SHT_RELA' or s['sh_info'] not in at: continue
            for r in s.iter_relocations():
                P, V, t = at[s['sh_info']] + r['r_offset'], value(r['r_info_sym']) + r['r_addend'], r['r_info_type']
                if t == 257: k.w64(P, V); continue
                ins = k.r32(P)
                if t in (282, 283): d = V - P >> 2; assert -(1 << 25) <= d < 1 << 25; k.w32(P, ins & 0xfc000000 | d & 0x3ffffff)
                elif t == 275: d = (V >> 12) - (P >> 12); k.w32(P, ins & 0x9f00001f | (d & 3) << 29 | (d >> 2 & 0x7ffff) << 5)
                elif t in (277, 278, 284, 285, 286): k.w32(P, ins & ~(0xfff << 10) | (V & 0xfff) >> {277: 0, 278: 0, 284: 1, 285: 2, 286: 3}[t] << 10)
                else: raise SystemExit('relocation %d' % t)
        self.out, self.proc, self.hold, self.looks, self.clock, self.stuck = [], {}, 0, 0, 0, False
        T = k.text
        def lookup(n, *_): return k.sym.get(T(n), 0)
        def fmt(m, f, *a):
            sp = u.reg_read(emu.UC_ARM64_REG_SP); it = iter(list(a) + [k.r64(sp + 8 * j) for j in range(12)])
            def one(x):
                if x[0] == '%%': return '%'
                v = next(it)
                return T(v) if x[0] == '%s' else '%08x' % (v & 0xffffffff) if 'x' in x[0] else str(v if 'l' in x[0] else (v & 0xffffffff) - (1 << 32 if x[0] == '%d' and v >> 31 & 1 else 0))
            self.out.append(re.sub(r'%%|%(?:llu|lu|u|d|s|08x)', one, T(f))); return 0
        def sleep(us): k.pause(us); self.clock += us * 1000; self.looks += 1; return 0
        def tv(ns, *_): u.reg_write(emu.UC_ARM64_REG_X0 + 1, ns % 10**9 // 1000); return ns // 10**9
        def qos(r, v, *_):
            if r != self.at['hold']: k.sent[r] = v & 0xffffffff; return 0
            self.hold = v & 0xffffffff; k.w64(k.DF + 0x350, k.khz); return 0
        def mdelay(ms, *_):
            """Samsung's INT driver reacts to the request, in another thread"""
            if self.stuck or self.hold <= k.khz: return 0
            return self.at_int(self.hold)
        for n, f in dict(kallsyms_lookup_name=lookup, __ioremap=lambda pa, *_: {0x10570000: TOPC}[pa], __iounmap=lambda *_: 0, proc_create_data=lambda n, m, p, o, d, *_: self.proc.update({T(n): o}) or 1,
                         remove_proc_entry=lambda n, *_: self.proc.pop(T(n)) and 0, seq_printf=fmt, seq_puts=lambda m, s, *_: self.out.append(T(s)) or 0, __copy_from_user=lambda a, b, n, *_: u.mem_write(a, bytes(u.mem_read(b, n))) or 0,
                         register_pm_notifier=lambda nb, *_: self.proc.update(pm=nb) or 0, unregister_pm_notifier=lambda *_: self.proc.pop('pm') and 0, pm_qos_add_request_trace=lambda *a: self.proc.update(qos=(a[3], a[4])) or 0,
                         pm_qos_update_request=qos, pm_qos_remove_request=lambda *_: self.proc.pop('qos') and 0, kthread_create_on_node=lambda f, *_: self.proc.update(thread=f) or k.TASK, wake_up_process=lambda *_: 1,
                         kthread_stop=lambda *_: self.proc.pop('thread') and 0, kthread_should_stop=lambda *_: int(self.looks >= self.goal), usleep_range=lambda a, b, *_: sleep(2000), msleep=mdelay, ktime_get=lambda *_: self.clock,
                         ns_to_timeval=tv, synchronize_sched=lambda *_: 0).items():
            if n in k.sym: k.hook(n, f)
        self.goal = 0
    def at_int(self, khz):
        """exynos7_devfreq_int_target() in the place of a sleep"""
        k = self.k; a = k.get(16); k.w64(a, khz); k.khz = khz; self.after_int = khz
        return k.sym['exynos7_devfreq_int_target'], (k.DEV, a, 0)
    def call(self, f, *a): r = self.k.call(self.at[f], *a, limit=60000000); return r - (1 << 32) if r >> 31 == 1 else r - (1 << 64) if r >> 63 else r
    def write(self, s): a = self.k.get(16); self.k.u.mem_write(a, s.encode() + b'\0'); return self.call('store', 0, a, len(s), 0)
    def read(self): self.out.clear(); assert self.call('show', 0, 0) == 0; return ''.join(self.out)
    def work(self, looks): self.looks, self.goal = 0, looks; assert self.call('work', 0) == 0

# ---- two phones: a has Samsung's kernel, b the same with the module ----------------------------------------------------------
random.seed(SEED); phones.bootloader(6 if SEED % 2 else 3, MHZ)
a, b = phones.Phone(image, kallsyms), phones.Phone(image, kallsyms); m = Module(b)
P = phones.Pair(a, b, moved=lambda: b.r32(m.at['moved']) & 255, hold=lambda: m.hold, later=lambda: m.work(26)); both, same, int_to = P.both, P.same, P.int_to
def stock(k):
    """what the module changes, as Samsung has it"""
    lists = [k.r64(0xffffffc0015428c8 + 8 * i) for i in range(21)]; ops = k.r64(k.clk('mfc_pll') + 8)
    uv = []
    for f in INT_KHZ: o = k.call('opp_find_freq_exact', k.DEV, f, 1); uv.append(k.r64(o + 32))
    return lists, uv, k.r64(k.RAM + 0x148), k.where(k.r64(ops + 0x20)), k.r32(SEL) & 15, k.source_is()
both(lambda k: k.domain('pd-vpp', True)); both(lambda k: k.domain('pd-disp', True)); int_to(200000); same('start')
before = stock(b); assert before[1] == INT_UV and before[5] == Speeds.slow
assert m.call('start') == 0 and stock(b) == before; same('loaded'); print(m.read(), end='')
for bad in ('668\n', '664', '604', '592', '601', 'x', '0', '6000000'): assert m.write(bad) == -22, bad
assert m.write('532\n') == 4 and stock(b) == before
m.stuck = True; assert m.write(GO) == -16 and stock(b) == before; m.stuck = False; both(lambda k: k.int_to(P.wish)); same('INT stays low'); print('loading changes nothing, and without a higher INT nothing starts')

assert m.write(GO) == 4 and m.hold == 0; both(lambda k: k.int_to(P.wish)); same('on')
now = stock(b); assert now[1][:9] == INT_UV[:9] and now[1][9:] == INT_UV[8:11] and now[0][:8] == before[0][:8] and now[0][10:] == before[0][10:] and now[4] == 2, now
both(lambda k: k.ram_to(0)); assert b.crossbar() == MHZ and a.crossbar() == 532; same('600'); m.work(1100); text = m.read(); assert 'GOOD' in text; print(text, end='')
for other in (608, MHZ):                                                # another speed while it runs
    phones.Speeds.fast = phones.Speeds.fast & 0xffff | other * (Speeds.fast >> 8 & 63) // 24 << 16; assert m.write('%d\n' % other) == 4 and b.crossbar() == other and m.hold == 0
both(lambda k: k.int_to(P.wish)); same('another speed and back')
P.levels(); P.random_steps(STEPS); print(m.read(), end=''); P.everybody(); P.storage(); P.never_steady()

# ---- sleep, off, unload ------------------------------------------------------------------------------------------------------------
nb = m.proc['pm']; assert b.r64(nb) == m.at['sleep_event']
assert m.call('sleep_event', nb, 3, 0) == 1 and b.crossbar() == 532 and b.source_is() == Speeds.slow and not b.running()
m.work(60); b.on(UFS); b.on(UFS, -1); assert b.crossbar() == 532; b.ram_to(1); b.ram_to(0); assert b.crossbar() == 532; assert m.call('sleep_event', nb, 4, 0) == 1 and b.crossbar() == MHZ
print('sleep starts at 532 MHz, 600 comes back afterwards')
int_to(200000); assert m.write('532\n') == 4; both(lambda k: k.int_to(P.wish)); assert stock(b) == before and b.crossbar() == 532 and 'thread' not in m.proc; both(lambda k: k.ram_to(0)); same('off')
for x in INT_KHZ: int_to(x); same(x)
assert m.write(GO) == 4 and b.crossbar() == MHZ; both(lambda k: k.int_to(P.wish))
m.call('stop'); both(lambda k: k.int_to(P.wish)); assert stock(b) == before and b.crossbar() == 532 and not m.proc, (m.proc, stock(b), before); same('gone')
print('532 and rmmod bring everything back')
assert m.call('start') == 0; m.write(GO); m.stuck = True; b.int_to(200000); assert m.write('532\n') == -16 and b.crossbar() == 532; m.call('stop'); assert not m.proc; int_to(100000); int_to(200000); same('INT stuck at rmmod')

# ---- other kernels, and clocks that somebody changed before -------------------------------------------------------------------------
c = phones.Phone(image, kallsyms); c.patched = True; n = Module(c); c.domain('pd-vpp', True); c.int_to(200000); clean = stock(c)
def refuse(at, value, size):
    old = bytes(c.u.mem_read(at, size)); c.guard = False; c.u.mem_write(at, value.to_bytes(size, 'little')); r = n.call('start'); c.u.mem_write(at, old); c.guard = True
    assert r == -19 and not n.proc and stock(c) == clean, (hex(at), r, n.proc)
row = 0xffffffc001543c38
for at, value, size in ((0xffffffc00084472c, 0xd503201f, 4), (0xffffffc001a36648, 0, 8), (0xffffffc001a36660, 0, 8), (c.RAM + 0x148, 0xffffffc000842844, 8), (0xffffffc001543808, 1552000, 8), (0xffffffc001543808, 1912000, 8),
                        (row + 8, 600000000, 8), (row + 24, 0xffffffc001543f00, 8), (0xffffffc0015428c8 + 64, 0xffffffc0015434e8, 8), (0xffffffc001545ca8 + 9 * 32 + 8, 266000000, 8), (0xffffffc0015434e8 + 11 * 32 + 8, 133000000, 8)): refuse(at, value, size)
assert n.call('start') == 0; c.guard = False
for at, value in ((CON, Speeds.fast), (CON, 234 << 16 | 12 << 8), (TOPC + 0x120, 150 << 16 | 6 << 8), (TOPC + 0x100, 0xa0960600)):
    old = c.r32(at); c.w32(at, value); r = n.write(GO); text = n.read(); c.w32(at, old); assert r == -16 and 'NOT AS EXPECTED' in text and stock(c) == clean and n.hold == 0, (r, text)
c.guard = True; assert 'NOT' not in n.read(); n.call('stop'); assert stock(c) == clean and not n.proc; print('another kernel, another module or a source with another speed: refused, nothing changed')
if len(sys.argv) > 7:                                                  # a kernel that does it by itself
    d = phones.Phone(sys.argv[7], kallsyms, int_uv=INT_UV[:9] + INT_UV[8:11]); d.patched = True; w = Module(d); d.domain('pd-vpp', True); d.int_to(200000); clean = stock(d)
    assert w.call('start') == 0 and 'not measuring' in w.read() and w.hold == 0; d.ram_to(0); assert d.crossbar() == MHZ; clean = stock(d); assert w.write(GO) == 4 and w.hold == 0 and stock(d) == clean; w.work(500)
    d.on(UFS); w.work(5); d.on(UFS, -1); w.work(5); text = w.read(); print(text, end=''); assert 'GOOD: %d MHz' % MHZ in text and 'storage' in text and 'moved away by the kernel' in text and w.hold == 0
    w.call('sleep_event', w.proc['pm'], 3, 0); assert d.crossbar() == MHZ and stock(d) == clean; assert w.write('532\n') == 4 and 'not measuring' in w.read() and d.crossbar() == MHZ; w.write(GO); w.call('stop')
    assert not w.proc and stock(d) == clean and d.crossbar() == MHZ; print('on a kernel that does it by itself the module only measures')
print('ALL PASSED')
