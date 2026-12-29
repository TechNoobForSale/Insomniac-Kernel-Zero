#!/usr/bin/env python3
"""Runs crosswatch.ko in the emulator on a made-up clock tree.

usage: test_crosswatch.py Image kallsyms.txt crosswatch.ko      (needs unicorn, pyelftools)
"""
import os, sys
from elftools.elf.elffile import ELFFile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + '/../../kernel')
import emu

image, kallsyms, ko = sys.argv[1:4]
k = emu.Kernel(image, kallsyms); u = k.u
MOD, OUT, TOPC, CCORE = 0xffffffbffc000000, 0xffffffbffd000000, 0xffffff80f8100000, 0xffffff80f8110000
u.mem_map(MOD, 0x10000); u.mem_map(OUT, 0x1000); u.mem_map(TOPC, 0x4000); u.mem_map(CCORE, 0x4000)
for a in range(emu.STACK, emu.STACK + 0x10000, 0x4000): u.mem_write(a + 8, b'\xff' * 8)          # thread_info.addr_limit

# ---- load the module ------------------------------------------------------
elf = ELFFile(open(ko, 'rb')); secs = list(elf.iter_sections()); at, stubs, p = {}, {}, MOD
for i, s in enumerate(secs):
    if s['sh_flags'] & 2 and s['sh_size']:
        at[i] = p; u.mem_write(p, s.data() if s['sh_type'] != 'SHT_NOBITS' else bytes(s['sh_size'])); p = p + s['sh_size'] + 0xfff & ~0xfff
symtab = elf.get_section_by_name('.symtab'); local = {y.name: at[y['st_shndx']] + y['st_value'] for y in symtab.iter_symbols() if y['st_shndx'] in at}
def value(i):
    y = symtab.get_symbol(i)
    if y['st_shndx'] != 'SHN_UNDEF': return at[y['st_shndx']] + y['st_value']
    return stubs.setdefault(y.name, OUT + 16 * len(stubs))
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


import re
def cstr(a): return bytes(u.mem_read(a, 256)).split(b'\0')[0].decode()
def text(s): a = k.alloc(64); u.mem_write(a, s.encode() + b'\0'); return a
k.w32(TOPC + 0x200, 0x111 | 2 << 16); k.w32(TOPC + 0x600, 0)
ON = 1 << 31 | 1 << 29
for off, m, p, s in ((0x110, 200, 3, 0), (0x120, 167, 6, 0), (0x100, 133, 6, 0), (0x130, 234, 6, 1)): k.w32(TOPC + off, ON | m << 16 | p << 8 | s)
# struct clk: name, parent at 0x18, parent_names 0x20, num_parents 0x30, enable_count 0x50
clks = {}
def clk(name, parent=0, on=0):
    c = clks[name] = k.alloc(0x80); u.mem_write(c, bytes(0x80)); k.w64(c, text(name)); k.w64(c + 0x18, parent); k.w32(c + 0x50, on); return c
fin = clk('fin_pll', 0, 9); bus1 = clk('bus1_pll', fin, 1); cci = clk('cci_pll', fin, 1); half = clk('ffac_topc_bus1_pll_div2', bus1, 1)
ccore = clk('mout_aclk_ccore_532', cci, 3); b0 = clk('mout_aclk_bus0_532', cci, 2); vpp = clk('mout_aclk_vpp0_400', bus1, 0); disp = clk('mout_aclk_disp_400', cci, 1)
names = k.alloc(96); k.w64(names, text('mout_bus0_pll_cmuc')); k.w64(names + 8, text('bus1_pll')); k.w64(ccore + 0x20, names); u.mem_write(ccore + 0x30, b'\x0c')
DATA, OPP = k.alloc(0x200), 0xffffffc001543800
k.w64(0xffffffc001a36648, DATA); k.w64(DATA + 0x148, k.sym['exynos7_devfreq_mif_set_freq']); TOP = k.r64(OPP + 8); k.w64(DATA + 0x120, TOP)
out, proc, now, n = [], {}, [0], [0]
def setsel(v): k.w32(TOPC + 0x208, v)
setsel(2)
# 1000 looks of 2 ms: RAM at the top in the first 800, the bus on the source in 100..299, the display in 250..349 and 900..999, the crossbar at 600 in 400..499
def world(i):
    k.w64(DATA + 0x120, TOP if i < 800 else 1552000)
    k.w64(b0 + 0x18, half if 100 <= i < 300 else cci); k.w64(disp + 0x18, bus1 if 250 <= i < 350 or i >= 900 else cci)
    setsel(1 if 400 <= i < 500 else 2); k.w32(TOPC + 0x120, ON | (150 if 400 <= i < 500 else 167) << 16 | 6 << 8)
def nap(*_): now[0] += 2000000; world(n[0]); n[0] += 1; return 0
def fmt(m, f, *a):
    f = cstr(f); a = list(a); sp = u.reg_read(emu.UC_ARM64_REG_SP); a += [k.r64(sp + 8 * j) for j in range(8)]; it = iter(a)
    out.append(re.sub(r'%%|%(?:llu|lu|u|d|s)', lambda x: '%' if x[0] == '%%' else cstr(next(it)) if x[0] == '%s' else str(next(it) & (1 << 64 if 'l' in x[0] else 1 << 32) - 1), f)); return 0
def tv(ns, *_): u.reg_write(emu.UC_ARM64_REG_X0 + 1, ns % 10**9 // 1000); return ns // 10**9
def thread(fn, arg, node, *_): proc['fn'] = fn; return 0xffffffc020000000
for name, f in dict(kallsyms_lookup_name=lambda s, *_: 0xaaa000 if cstr(s) == '__clk_lookup' else k.sym.get(cstr(s), 0), __ioremap=lambda *_: TOPC, __iounmap=lambda *_: 0,
                    proc_create_data=lambda *a: proc.update(ops=a[3]) or 1, remove_proc_entry=lambda *_: 0, printk=lambda *_: 0, seq_puts=lambda m, s, *_: out.append(cstr(s)) or 0, seq_printf=fmt,
                    kthread_create_on_node=thread, wake_up_process=lambda *_: 0, kthread_stop=lambda *_: proc.update(halted=1) or 0, kthread_should_stop=lambda *_: int(n[0] >= 1000), usleep_range=nap,
                    ktime_get=lambda *_: now[0], ns_to_timeval=tv, msleep_interruptible=lambda *_: 0, __copy_from_user=lambda a, b, c, *_: u.mem_write(a, bytes(u.mem_read(b, c))) or 0,
                    memset=lambda a, c, z, *_: u.mem_write(a, bytes([c & 255]) * z) or a, mutex_lock=lambda *_: 0, mutex_unlock=lambda *_: 0).items():
    if name in stubs: k.hook(stubs[name], f)
if 'strcmp' in stubs: k.hook(stubs['strcmp'], lambda a, b, *_: int(cstr(a) != cstr(b)))
u.mem_map(0xaaa000, 0x1000); k.hook(0xaaa000, lambda s, *_: clks.get(cstr(s), 0))
def write(s): a = text(s); return k.call(local['store'], 0, a, len(s), 0) & 0xffffffffffffffff
assert k.call(local['start']) == 0 and write('x') >> 63 and write('1\n') == 2
k.call(proc['fn'], 0); assert k.call(local['show'], 0, 0) == 0; t = ''.join(out); print(t)
for want in ('RAM at %d MHz: 80.0 %%' % (TOP // 1000), 'by others: 35.0 %', 'at the top: 31.2 %', 'went 3 times (RAM at the top: 2)', 'one piece 500 ms', ' 532: 90.0, 87.5\n', ' 600: 10.0, 12.5\n', 'aclk_bus0_532: 20.0, 25.0\n', 'aclk_disp_400: 20.0, 12.5\n'):
    assert want in t, want
assert 'ccore' not in t and 'vpp' not in t
k.w64(bus1 + 0x18, cci); assert k.call(local['start']) >> 31 & 1; print('ALL PASSED')
