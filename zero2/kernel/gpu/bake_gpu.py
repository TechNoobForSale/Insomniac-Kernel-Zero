#!/usr/bin/env python3
"""Adds GPU steps above 852 MHz to the GPU772 kernel image, and /sys/kernel/gpu for
monitoring apps (gpu_files.c).

usage: bake_gpu.py [--mhz 940,904,872] [--add UV,UV,UV] [--name TEXT] Image Image.out kallsyms.txt LLVM_BIN_DIR
       bake_gpu.py --dt dt dt.out

Image is GPU772 itself or one that kernel/mif/bake.py made from it. The phone still
starts with 772 MHz as the highest speed, until the owner picks more in a kernel app
(or writes it to /sys/devices/14ac0000.mali/max_clock).

--mhz   the new speeds, highest first, at most six. The PLL runs from 24 MHz: speed = 24 * M / 6, so
        steps of 4 MHz.
--add   microvolts on top of the chip's own 852 MHz voltage, for each of them. The kernel
        never goes above Samsung's limit of 1000 mV by itself. By hand (volt_table),
        1100 mV is the highest it takes.
--dt    raises the supply's limit in the device tree from 1000 to 1100 mV, or the power
        driver refuses more.

Every place is compared with its old content first, so any other image is refused.
"""
import argparse, hashlib, os, struct, subprocess, sys, tempfile

BASE = 0xffffffc000205000
CAVE, CAVE_END = 0xffffffc00020f500, 0xffffffc00020f800
MAX_UV = 1100000

ap = argparse.ArgumentParser(usage=__doc__)
ap.add_argument('--dt', action='store_true')
ap.add_argument('--mhz', type=lambda t: [int(x) for x in t.split(',')], default=[940, 904, 872])
ap.add_argument('--add', type=lambda t: [int(x) for x in t.split(',')], default=[37500, 25000, 12500])
ap.add_argument('--name')
ap.add_argument('files', nargs='+')
arg = ap.parse_args()

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + '/..')
import dt

if arg.dt:
    if len(arg.files) != 2: ap.error('--dt dt dt.out')
    new = bytearray(open(arg.files[0], 'rb').read())
    node, = [x for x in dt.props(new).values() if x.get('regulator-name', (0, b''))[1] == b'vdd_g3d\0']      # BUCK6
    dt.put(new, node['regulator-max-microvolt'], 1000000, MAX_UV)
    open(arg.files[1], 'wb').write(new)
    print(hashlib.sha256(new).hexdigest(), arg.files[1]); sys.exit()

if len(arg.files) != 4: ap.error('wrong number of files')
src, out, kallsyms, llvm = arg.files
MHZ, ADD = arg.mhz, arg.add
NEW = len(MHZ); ROWS = 8 + NEW
assert 1 <= NEW <= 6 and 1200 >= MHZ[0] and MHZ[-1] > 852 and MHZ == sorted(set(MHZ), reverse=True) and all(m % 4 == 0 for m in MHZ), 'steps of 4 MHz above 852, highest first'
assert len(ADD) == NEW and all(a % 6250 == 0 and 0 <= a <= 175000 for a in ADD) and ADD == sorted(ADD, reverse=True), 'one voltage for each speed'
I = bytearray(open(src, 'rb').read()); orig = bytes(I); done = []

def put(va, old, new, what):
    o = va - BASE
    assert len(old) == len(new) and I[o:o + len(old)] == old, '%s: unexpected content at %#x: %s' % (what, va, I[o:o + len(old)].hex())
    assert not any(a < va + len(new) and va < b for a, b in done), what
    done.append((va, va + len(new)))
    I[o:o + len(new)] = new
def u32(va, old, new, what): put(va, struct.pack('<I', old), struct.pack('<I', new), what)
def u64(va, old, new, what): put(va, struct.pack('<Q', old), struct.pack('<Q', new), what)
def get(va, n): return bytes(I[va - BASE:va - BASE + n])

sym = {}
for l in open(kallsyms):
    a, _, n = l.split()[:3]
    sym.setdefault(n, int(a, 16))

# ---- PLL: 24 MHz * M / 6, Samsung's own row for 772 MHz is 193 / 6 --------
PLL = 0xffffffc00106a8c0                                             # read-only, unused space behind it
rows = get(PLL, 8 * 24)
assert struct.unpack_from('<Q4I', rows) == (852000000, 6, 213, 0, 0) and struct.unpack_from('<Q4I', rows, 24) == (772000000, 6, 193, 0, 0)
new = b''.join(struct.pack('<Q4I', m * 1000000, 6, m // 4, 0, 0) for m in MHZ) + rows + bytes(24)
put(PLL, rows + bytes(24 * NEW + 24), new, 'GPU PLL rows')

# ---- the driver's settings move to read-only space, the longer table takes their place --------
ATTR, ATTR2, N = 0xffffffc0013414d8, PLL + (24 * (ROWS + 1) + 15 & ~15), 58
OLD, TAB = 0xffffffc001341900, 0xffffffc0013414e0
attr = [struct.unpack_from('<IIQ', get(ATTR, 16 * N), 16 * i) for i in range(N)]
want = {0: 852, 1: 852, 2: 266, 10: OLD, 11: OLD, 12: OLD, 13: OLD, 14: 8, 15: 8, 16: 8, 17: 8}
assert all(attr[i][0] == i and attr[i][2] == v for i, v in want.items()) and attr[57][0] == 59
assert [x[0] for x in attr] == sorted({x[0] for x in attr} , key=[x[0] for x in attr].index)
val = {0: MHZ[0], 1: MHZ[0], 10: TAB, 11: TAB, 12: TAB, 13: TAB, 14: ROWS, 15: ROWS, 16: ROWS, 17: ROWS}
moved = b''.join(struct.pack('<IIQ', i, z, val.get(i, v)) for i, z, v in attr)
put(ATTR2, bytes(len(moved) + 64), moved + bytes(64), 'settings')     # the lookup reads 61 entries, the last ones stay empty
assert ATTR2 + 16 * 62 <= 0xffffffc00106b000
def adrp(rd, va, to): d = (to >> 12) - (va >> 12); return 0x90000000 | (d & 3) << 29 | (d >> 2 & 0x7ffff) << 5 | rd
def add(rd, to): return 0x91000000 | (to & 0xfff) << 10 | rd << 5 | rd
for a, b in ((0xffffffc0005376b4, 4), (0xffffffc0005376c4, 12), (0xffffffc0005376ec, 12)):
    u32(a, adrp(0, a, ATTR), adrp(0, a, ATTR2), 'settings'); u32(a + b, add(0, ATTR), add(0, ATTR2), 'settings')

tab = bytearray(get(OLD, 8 * 48)); row = list(struct.unpack_from('<6IQ4I', tab))
assert [struct.unpack_from('<I', tab, 48 * i)[0] for i in range(8)] == [852, 772, 700, 600, 544, 420, 350, 266] and row[3:7] == [98, 100, 1, 0]
struct.pack_into('<I', tab, 16, 99)                                  # 852 is no longer the last step up
top = b''
for i, m in enumerate(MHZ):
    row[0], row[1], row[4] = m, 0, 99 if i else 100
    top += struct.pack('<6IQ4I', *row)
assert TAB + 48 * ROWS <= ATTR + 16 * N
put(TAB, get(TAB, 48 * ROWS), top + bytes(tab), 'GPU table')
u32(0xffffffc00053769c, 0xb9406000, 0xb9400000 | 12 * (NEW + 2) << 10, 'voltage table 12: 700 MHz is further down now')

# ---- volt_table and max_clock (Zero's files) --------------------------------
VT, MC = 0xffffffc00106a360, 0xffffffc00106a4a0
STATE = 0xffffffc001540448; DROP = STATE + 312
assert get(DROP, 4 * ROWS) == bytes(4 * ROWS)
u64(VT + 32, OLD, TAB, 'volt_table'); u64(VT + 40, OLD + 4, TAB + 4, 'volt_table'); u64(VT + 48, STATE + 200, DROP, 'volt_table')
u32(VT + 64, 8, ROWS, 'volt_table'); u32(VT + 76, 1000000, MAX_UV, 'volt_table')
u64(MC + 32, OLD, TAB, 'max_clock'); u32(MC + 64, 8, ROWS, 'max_clock')
u32(0xffffffc00020796c, 0xf100203f, 0xf100003f | ROWS << 10, 'gpu_uv: rows')
u64(BASE + 0x2c20, STATE + 196, DROP - 4, 'gpu_uv')

# ---- code -------------------------------------------------------------------
here = os.path.dirname(os.path.abspath(__file__))
ext = {n: sym[n] for n in ('gpu_dvfs_decide_max_clock', 'cal_get_table_ver', 'exynos7420_cl_dvfs_stop', 'exynos7420_cl_dvfs_start')}
ext.update(GPU_CAP=STATE + 300, pll_wait_done=0xffffffc000833158, pkbdev=0xffffffc001700c18, kernel_kobj=0xffffffc0016a4b30)
ext.update({n: sym[n] for n in ('gpu_control_is_power_on', 'snprintf', 'show_clock', 'gpu_create_sysfs_file', 'kobject_create_and_add', 'sysfs_create_files')})
assert struct.unpack('<Q', get(sym['__ksymtab_kernel_kobj'], 8))[0] == ext['kernel_kobj']
CONST = ATTR2 + 16 * 62                                             # read-only data behind the settings
with tempfile.TemporaryDirectory() as d:
    R = lambda *c: subprocess.run([os.path.join(llvm, c[0]), *c[1:]], check=True, capture_output=True, text=True).stdout
    R('clang', '-target', 'aarch64-linux-gnu', '-c', '-DNEW=%d' % NEW, '-DADDS=' + ','.join(map(str, ADD)), here + '/cave_gpu.S', '-o', d + '/c.o')
    R('clang', '-target', 'aarch64-linux-gnu', '-mcpu=cortex-a53', '-Os', '-Wall', '-Wextra', '-Werror', '-ffreestanding', '-fno-pic', '-mgeneral-regs-only', '-ffixed-x18',
      '-fno-stack-protector', '-fomit-frame-pointer', '-fno-asynchronous-unwind-tables', '-c', here + '/gpu_files.c', '-o', d + '/f.o')
    open(d + '/c.lds', 'w').write('''SECTIONS { . = %#x; .code : { *c.o(.text) *f.o(.text) } . = %#x; .const : { *(.rodata*) }
        .bad : { *(.data*) *(.bss*) } ASSERT(SIZEOF(.bad) == 0, "data") }''' % (CAVE, CONST))
    R('ld.lld', '--fix-cortex-a53-843419', '-T', d + '/c.lds', *['--defsym=%s=%#x' % x for x in ext.items()], d + '/c.o', d + '/f.o', '-o', d + '/c.elf')
    for s in ('code', 'const'): R('llvm-objcopy', '-O', 'binary', '-j', '.' + s, d + '/c.elf', d + '/' + s)
    code, const = (open(d + '/' + s, 'rb').read() for s in ('code', 'const'))
    at = {l.split()[2]: int(l.split()[0], 16) for l in R('llvm-nm', d + '/c.elf').splitlines()}
assert at['new_gpu_configure'] == CAVE and CAVE + len(code) <= CAVE_END, hex(len(code))
put(CAVE, bytes(len(code)), code, 'padding')
assert CONST + len(const) <= 0xffffffc00106b000; put(CONST, bytes(len(const)), const, 'read-only padding')

def br(va, to, link=1): return 0x14000000 | link << 31 | (to - va >> 2 & 0x3ffffff)
configure, margin = 0xffffffc000207a10, 0xffffffc000207ac8           # Zero's versions
for va, old, new in ((0xffffffc00053c728, configure, 'new_gpu_configure'),
                     (0xffffffc00053af04, margin, 'new_gpu_margin'), (0xffffffc00053b8c0, margin, 'new_gpu_margin'),
                     (0xffffffc00053af24, sym['exynos7420_cl_dvfs_stop'], 'new_gpu_cl_stop'),
                     (0xffffffc00053b8e0, sym['exynos7420_cl_dvfs_stop'], 'new_gpu_cl_stop'),
                     (0xffffffc000538b94, sym['exynos7420_cl_dvfs_stop'], 'new_gpu_cl_stop'),
                     (0xffffffc00053afa4, sym['exynos7420_cl_dvfs_start'], 'new_gpu_cl_start'),
                     (0xffffffc00053b964, sym['exynos7420_cl_dvfs_start'], 'new_gpu_cl_start')):
    u32(va, br(va, old), br(va, at[new]), new)
u32(0xffffffc000536ac0, br(0xffffffc000536ac0, sym['gpu_create_sysfs_file']), br(0xffffffc000536ac0, at['new_gpu_files']), 'sysfs')
u32(0xffffffc0005379d0, 0xb8b9d821, br(0xffffffc0005379d0, at['new_gpu_hpm']), 'speed monitor')
u32(0xffffffc0008331bc, 0xf9401a60, br(0xffffffc0008331bc, at['new_pll_wait'], 0), 'PLL wait')

# ---- the name: voltage apps renew their saved list of stock voltages when it changes --------
if arg.name:
    name = arg.name.encode(); assert b' ' not in name[:8] and len(name) < 60
    uts, banner = 0xffffffc0012c06fe, 0xffffffc000a88078
    old = get(uts, 65).rstrip(b'\0'); assert old.startswith(b'3.10.61-Insomniac')
    put(uts, get(uts, 65), name.ljust(65, b'\0'), 'name')
    size = I.index(0, banner - BASE) - (banner - BASE)
    while I[banner - BASE + size] == 0 and size < 150: size += 1     # an earlier, shorter name left room
    line = get(banner, size).rstrip(b'\0'); assert line.count(old) == 1
    line = line.replace(old, name); assert len(line) <= size, 'name too long'
    put(banner, get(banner, size), line.ljust(size, b'\0'), 'name')

open(out, 'wb').write(I)
print('%d bytes changed, %d of new code, GPU steps %s MHz (+%s mV over 852 MHz, at most 1000 mV)' % (sum(a != b for a, b in zip(I, orig)), len(code), ', '.join(map(str, MHZ)), ' / +'.join('%g' % (a / 1000) for a in ADD)))
print(hashlib.sha256(I).hexdigest(), out)
