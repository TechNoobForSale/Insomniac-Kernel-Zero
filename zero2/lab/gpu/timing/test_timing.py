#!/usr/bin/env python3
"""Runs gpu_timing.ko together with the kernel's own cal_set_ema() in the emulator.

usage: test_timing.py Image kallsyms.txt gpu_timing.ko      (needs unicorn, pyelftools)
"""
import os, struct, sys
from elftools.elf.elffile import ELFFile
from unicorn import *
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + '/../../../kernel')
import emu

image, kallsyms, ko = sys.argv[1:4]
k = emu.Kernel(image, kallsyms); u = k.u
MOD, OUT, SYSREG, WORD, G3D = 0xffffffbffc000000, 0xffffffbffd000000, 0xffffff80f8156000, 0xffffffc00161bf54, 4
u.mem_map(MOD, 0x10000); u.mem_map(OUT, 0x1000); u.mem_map(SYSREG, 0x4000)
for a in range(emu.STACK, emu.STACK + 0x10000, 0x4000): u.mem_write(a + 8, b'\xff' * 8)          # thread_info.addr_limit
FUSED = 3 << 21 | 3 << 23 | 3 << 25 | 1 << 29                       # both S6 whose boot log is known: 3, 3, 3 and 0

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

text, said, proc, seen = [], [], {}, []
def cstr(a): return bytes(u.mem_read(a, 256)).split(b'\0')[0].decode()
def seq_printf(m, f, *a): text.append(cstr(f) % tuple(x & 0xffffffff for x in a[:cstr(f).count('%')])); return 0
def remap(pa, size, *_): assert (pa, size) == (0x10051224, 4); seen.append('map'); return SYSREG + 0x1224
def proc_make(name, mode, parent, ops, data): assert cstr(name) == 'gpu_timing' and mode & 0o777 == 0o600; proc['ops'] = ops; return 1
def copy(to, src, n): u.mem_write(to, bytes(u.mem_read(src, n))); return 0
def sscanf(s, f, a, b): 
    v = cstr(s).split(); n = 0
    for x, to in zip(v, (a, b)):
        if not x.isdigit(): break
        k.w32(to, int(x)); n += 1
    return n
for name, f in dict(printk=lambda *a: said.append(cstr(a[0])) or 0, kallsyms_lookup_name=lambda n, *_: k.sym.get(cstr(n), 0), seq_printf=seq_printf, __ioremap=remap,
                    __iounmap=lambda *_: seen.append('unmap') or 0, proc_create_data=lambda *a: proc_make(*a[:5]), remove_proc_entry=lambda *_: proc.clear() or 0,
                    __copy_from_user=lambda *a: copy(*a[:3]), sscanf=lambda *a: sscanf(*a[:4]), memset=lambda a, c, n, *_: u.mem_write(a, bytes([c & 255]) * n) or a).items():
    if name in stubs: k.hook(stubs[name], f)

def timing(uv):                                                     # what the kernel's own code writes for this voltage
    k.w32(SYSREG + 0x1224, 0); k.call('exynos_set_ema', G3D, uv); r = k.r32(SYSREG + 0x1224); assert r & ~0x30 == 1; return r >> 4
def all_of(): return [timing(x) for x in (950000, 900000, 893750, 800000, 793750, 700000, 693750)]
def write(s):
    a = k.alloc(64); u.mem_write(a, s.encode() + b'\0'); r = k.call(local['store'], 0, a, len(s), 0); return r - (1 << 64) if r >> 63 else r
def read(): text.clear(); assert k.call(local['show'], 0, 0) == 0; return ''.join(text)

k.w32(WORD, FUSED); others = [k.r32(WORD + 4 * i) for i in (-5, -4, -3, -2, -1, 1, 2, 3)]
assert all_of() == [3] * 7
assert k.call(local['start']) == 0 and k.r32(WORD) == FUSED and all_of() == [3] * 7
print('loading changes nothing')
for s, want in (('2\n', [2, 2, 3, 3, 3, 3, 3]), ('1\n', [1, 1, 3, 3, 3, 3, 3]), ('1 800\n', [1, 1, 1, 1, 3, 3, 3]), ('2 800\n', [2, 2, 2, 2, 3, 3, 3]), ('1', [1, 1, 3, 3, 3, 3, 3]),
                ('3\n', [3] * 7), ('2\n', [2, 2, 3, 3, 3, 3, 3]), ('0\n', [3] * 7)):
    n = write(s); assert n == len(s) and all_of() == want, (s, n, all_of())
    print('%-7s -> 950 mV %d, 900 mV %d, 893.75 mV %d, 800 mV %d, 793.75 mV %d, 700 mV %d, 693.75 mV %d' % (repr(s), *want))
assert k.r32(WORD) == FUSED
write('2\n')
for bad in ('4\n', '-1\n', '2 700\n', 'x\n', '\n', '2 900 and much more\n'): assert write(bad) < 0 and all_of() == [2, 2, 3, 3, 3, 3, 3], bad
print('nonsense is refused')
timing(925000); print(read(), end='')
k.call(local['stop']); assert k.r32(WORD) == FUSED and all_of() == [3] * 7 and not proc and seen == ['map', 'unmap']
assert others == [k.r32(WORD + 4 * i) for i in (-5, -4, -3, -2, -1, 1, 2, 3)]
print('rmmod brings the fused values back')
a = k.sym['cal_set_ema'] + 0x21c; w = k.r32(a); k.w32(a, w ^ 1 << 10)
assert k.call(local['start']) >> 31 & 1 and not proc and 'another kernel' in said[-1] and k.r32(WORD) == FUSED; k.w32(a, w)
print('another kernel is refused\nALL PASSED')
