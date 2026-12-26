#!/usr/bin/env python3
"""Gradual throttling for the GPU772 kernel image (heat.c says how it works).

usage: bake_heat.py Image Image.out kallsyms.txt LLVM_BIN_DIR
       bake_heat.py --dt dt dt.out

Image is GPU772 itself or one that kernel/mif/bake.py or kernel/gpu/bake_gpu.py made from
it. The temperatures are in the device tree: dt is the one of Insomniac Kernel Zero.

Every place is compared with its old content first, so any other image is refused.
"""
import hashlib, os, struct, subprocess, sys, tempfile

here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, here + '/..')
import dt

LIMIT = 98                                              # degrees, the CPU's limit
#        old °C  new  big, little MHz: old        new
STAGES = [(95, LIMIT, 1704, 1500, 800, 400),            # stage 0: here the guard starts, and its slowest speeds
          (96, 101,   1300, 1400, 1300, 1400),          # stages 1 to 4: at once
          (97, 102,    800, 1200,  800, 1200),
          (98, 103,    800, 1000,  800, 1000),
          (99, 104,    800,  400,  800,  400)]
WAKE = [(95, 90), (96, 94), (97, 96), (98, 98), (99, 99)]       # the sensors report these by themselves
HOTPLUG = (98, 103), (93, 95)                           # big cores off, and on again below

if sys.argv[1:2] == ['--dt'] and len(sys.argv) == 4:
    d = bytearray(open(sys.argv[2], 'rb').read()); p = dt.props(d); tmu = '/tmu@10060000'
    for i, (old, new, big, little, big2, little2) in enumerate(STAGES):
        n = p[tmu + '/throttle_table/throttle_tab_%d' % i]
        dt.put(d, n['temp'], old, new)
        dt.put(d, n['freq_max_cluster1'], big * 1000, big2 * 1000); dt.put(d, n['freq_max_cluster0'], little * 1000, little2 * 1000)
    for i, (old, new) in enumerate(WAKE): dt.put(d, p[tmu + '/trigger_level_table/trigger_level_%d' % i]['temp'], old, new)
    dt.put(d, p[tmu]['hotplug_out_threshold'], *HOTPLUG[0]); dt.put(d, p[tmu]['hotplug_in_threshold'], *HOTPLUG[1])
    top = p[tmu + '/trigger_level_table/trigger_level_7']
    assert (top['temp'][1], top['enable'][1]) == (struct.pack('>I', 115), struct.pack('>I', 1))        # the hardware switches the phone off
    open(sys.argv[3], 'wb').write(d); print(hashlib.sha256(d).hexdigest(), sys.argv[3]); sys.exit()
if len(sys.argv) != 5: sys.exit(__doc__)

src, out, kallsyms, llvm = sys.argv[1:]
BASE = 0xffffffc000205000
I = bytearray(open(src, 'rb').read()); orig = bytes(I)
def put(va, old, new, what):
    o = va - BASE
    assert len(old) == len(new) and I[o:o + len(old)] == old, '%s: unexpected content at %#x: %s' % (what, va, I[o:o + len(old)].hex())
    I[o:o + len(new)] = new
sym = {}
for l in open(kallsyms):
    a, _, n = l.split()[:3]
    sym.setdefault(n, int(a, 16))

PAD, PAD_END = 0xffffffc000207c90, 0xffffffc000208000                # unused, behind Zero's code
GOV, GOV_END = sym['thermal_zone_trip_update'], sym['thermal_gov_step_wise_register']
STEP_WISE_SHA = 'b2213bdb5a94f65f5673a65ffedcd5d3afd967f50119a9b66103193800301386'
HEAT, HEAT_END = 0xffffffc0015405c8, 0xffffffc0015405f8               # unused data, behind Zero's and the GPU steps' values
VT = 0xffffffc00106a360                                              # volt_table: where the owner's GPU voltages are, how many
uv, rows = struct.unpack_from('<Q', I, VT + 48 - BASE)[0], struct.unpack_from('<I', I, VT + 64 - BASE)[0]
assert rows in range(8, 19) and uv + 4 * rows <= HEAT and not any(I[HEAT - BASE:HEAT_END - BASE]), 'the memory for heat.c is in use'
ext = {n: sym[n] for n in ('mutex_lock', 'mutex_unlock', 'cpufreq_quick_get_max', 'cpufreq_cooling_get_level', 'gpu_dvfs_clock_lock', 'exynos_gpu_call_notifier')}
ext.update(heat=HEAT, jiffies=0xffffffc0012ba100, pkbdev=0xffffffc001700c18, gpu_cap=0xffffffc001540448 + 300)

with tempfile.TemporaryDirectory() as d:
    R = lambda *c: subprocess.run([os.path.join(llvm, c[0]), *c[1:]], check=True, capture_output=True, text=True).stdout
    R('clang', '-target', 'aarch64-linux-gnu', '-mcpu=cortex-a53', '-Os', '-Wall', '-Wextra', '-Werror', '-ffreestanding', '-fno-pic', '-mgeneral-regs-only',
      '-ffixed-x18', '-fno-stack-protector', '-fomit-frame-pointer', '-fno-asynchronous-unwind-tables', '-ffunction-sections', '-c', here + '/heat.c', '-o', d + '/h.o')
    open(d + '/h.lds', 'w').write('''SECTIONS { . = %#x; .guard : { *(.text.heat_guard) } . = %#x; .rest : { *(.text.*) }
        .bad : { *(.data*) *(.bss*) *(.rodata*) } ASSERT(SIZEOF(.bad) == 0, "data") }''' % (PAD, GOV))
    R('ld.lld', '--fix-cortex-a53-843419', '-T', d + '/h.lds', *['--defsym=%s=%#x' % x for x in ext.items()], d + '/h.o', '-o', d + '/h.elf')
    part = {}
    for s in ('guard', 'rest'):
        R('llvm-objcopy', '-O', 'binary', '-j', '.' + s, d + '/h.elf', d + '/' + s); part[s] = open(d + '/' + s, 'rb').read()
    at = {l.split()[2]: int(l.split()[0], 16) for l in R('llvm-nm', d + '/h.elf').splitlines()}
assert at['heat_guard'] == PAD and PAD + len(part['guard']) <= PAD_END and GOV + len(part['rest']) <= GOV_END

put(PAD, bytes(len(part['guard'])), part['guard'], 'padding')
old = bytes(I[GOV - BASE:GOV_END - BASE]); assert hashlib.sha256(old).hexdigest() == STEP_WISE_SHA, 'step_wise ' + hashlib.sha256(old).hexdigest()
put(GOV, old, part['rest'].ljust(len(old), b'\0'), 'step_wise')
put(0xffffffc00152fe08, struct.pack('<Q', sym['step_wise_throttle']), struct.pack('<Q', at['heat_guard']), 'thermal_gov_step_wise.throttle')
bl = lambda va, to: struct.pack('<I', 0x94000000 | to - va >> 2 & 0x3ffffff)
HOOK = 0xffffffc0007ba198
put(HOOK, bl(HOOK, sym['exynos_gpu_call_notifier']), bl(HOOK, at['gpu_heat']), 'exynos_tmu_read')
assert I[HEAT - BASE:HEAT - BASE + 48] == bytes(48)

open(out, 'wb').write(I)
print('%d bytes changed, %d of new code, CPU limit %d degrees' % (sum(a != b for a, b in zip(I, orig)), len(part['guard']) + len(part['rest']), LIMIT))
print(hashlib.sha256(I).hexdigest(), out)
