#!/usr/bin/env python3
"""Lets the kernel's throttling work against a simple model of a phone heating up.

usage: emu_heat.py Image dt kallsyms.txt        (needs unicorn)

From the sensor reading to the speed limits all code is the kernel's own, with the
temperatures and speeds of the given device tree. The model only knows roughly how much
power each speed takes, so its numbers compare throttling methods. They don't predict a phone.
"""
import math, os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + '/..')
import dt, emu

k = emu.Kernel(sys.argv[1], sys.argv[3]); sym = k.sym
p = dt.props(open(sys.argv[2], 'rb').read()); tmu = '/tmu@10060000'
val = lambda n, x: struct.unpack('>I', p[tmu + n][x][1])[0]
TAB = [(val('/throttle_table/throttle_tab_%d' % i, 'temp'), val('/throttle_table/throttle_tab_%d' % i, 'freq_max_cluster0'), val('/throttle_table/throttle_tab_%d' % i, 'freq_max_cluster1')) for i in range(5)]
WAKE = [val('/trigger_level_table/trigger_level_%d' % i, 'temp') for i in range(8) if val('/trigger_level_table/trigger_level_%d' % i, 'enable')]
NEW = k.r64(0xffffffc00152fe08) != sym['step_wise_throttle']

# ---- what the drivers have built at boot ----------------------------------
ZONE, NOTIFY, JIFFIES, PKBDEV, CAP = 0xffffffc001a1e788, 0xffffffc001a1e750, 0xffffffc0012ba100, 0xffffffc001700c18, 0xffffffc001540448 + 300
zone, conf, data, pdata, tz, regs = (k.alloc(n) for n in (0x80, 0x200, 0x200, 0x200, 0x400, 0x1000))
k.w64(ZONE, zone); k.w64(zone + 8, tz); k.w64(zone + 0x48, conf); k.w32(0xffffffc0012d0040, 8)
k.w64(conf + 0x10, sym['exynos_tmu_read']); k.w64(conf + 0x188, data); k.w32(conf + 0x170, 1); k.w32(conf + 0x174, 4)
for i, t in enumerate(TAB): k.w32(conf + 0x20 + 4 * i, t[0])
k.w64(data, pdata); k.w32(pdata + 0x13c, val('', 'hotplug_out_threshold')); k.w32(pdata + 0x140, val('', 'hotplug_in_threshold'))
for i in range(4): k.w64(data + 0x28 + 8 * i, regs)
OPS = k.alloc(0x80)
for off, n in ((0x10, 'exynos_get_temp'), (0x18, 'exynos_get_mode'), (0x28, 'exynos_get_trip_type'), (0x30, 'exynos_get_trip_temp'), (0x60, 'exynos_get_trend'), (0x70, 'exynos_throttle_cpu_hotplug')): k.w64(OPS + off, sym[n])
k.w32(zone, 1); k.w32(tz + 0x2b0, 5); k.w32(tz + 0x2b4, 100); k.w32(tz + 0x2b8, 500); k.w64(tz + 0x2d8, OPS); k.w64(tz + 0x2e8, 0xffffffc00152fdf0)

# ---- speeds: a chip that runs at 2100 / 1500 MHz, as sold ------------------
TABLES = [0xffffffc001532918, 0xffffffc0015327d0]
SPEEDS = [[], []]
for c, top in ((0, 1500000), (1, 2100000)):
    a = TABLES[c]
    while (f := k.r32(a + 4)) != 0xfffffffe:
        if f > top: k.w32(a + 4, 0xffffffff)
        else: SPEEDS[c].append(f)
        a += 8
policy = [k.alloc(0x200) for _ in range(2)]; online = [True, True]; user = [1500000, 2100000]
for c in range(2): k.w32(policy[c] + 0x14, 4 * c)
def policy_update(cpu, *a):                                             # cpufreq_update_policy(): the owner's limits, then the notifier
    c = cpu >> 2; q = policy[c]
    k.w32(q + 0x28, SPEEDS[c][-1]); k.w32(q + 0x2c, user[c]); k.w32(q + 0x74, user[c])
    return ('cpufreq_thermal_notifier', (0, 0, q))
def someone_writes_scaling_max():
    for c in range(2): k.w32(policy[c] + 0x2c, user[c])
k.hook('cpufreq_update_policy', policy_update)
k.hook('is_cpufreq_valid', lambda cpu, *a: online[cpu >> 2])
k.hook('cpufreq_cpu_get', lambda cpu, *a: policy[cpu >> 2] if online[cpu >> 2] else 0)
k.hook('cpufreq_frequency_get_table', lambda cpu, *a: TABLES[cpu >> 2])
for c in range(2): policy_update(4 * c); k.w32(policy[c] + 0x2c, user[c])

prev = tz + 0x2f0; cdevs = []
for c in range(2):
    cd, cc = k.alloc(0x2c0), k.alloc(0x40); cdevs.append((cd, cc))
    co = k.alloc(0x18); k.w64(co, sym['cpufreq_get_max_state']); k.w64(co + 8, sym['cpufreq_get_cur_state']); k.w64(co + 0x10, sym['cpufreq_set_cur_state'])
    k.w64(cd + 0x298, cc); k.w64(cd + 0x2a0, co); k.w64(cc + 0x18, 0xf << 4 * c); k.w64(zone + 0x10 + 8 * c, cd)
    inst = []
    for i, (_, little, big) in enumerate(TAB):
        n = k.alloc(0xa0); inst.append(n)
        k.w64(n + 0x18, tz); k.w64(n + 0x20, cd); k.w32(n + 0x28, i); k.w64(n + 0x30, k.call('cpufreq_cooling_get_level', 4 * c, (little, big)[c])); k.w64(n + 0x38, 0); k.w64(n + 0x40, -1)
        assert k.r64(n + 0x30) == SPEEDS[c].index((little, big)[c])
        k.w64(prev, n + 0x80); prev = n + 0x80
    k.hook('thermal_cdev_update', lambda cd, *a: old_update(cd))
    cdevs[c] += (inst,)
k.w64(prev, tz + 0x2f0)
def old_update(cd):                                                      # thermal_cdev_update(), without its list handling
    if k.r(cd + 0x2a8, 'B'): return 0
    k.w(cd + 0x2a8, 1, 'B')
    t = [k.r64(n + 0x40) for d, _, inst in cdevs if d == cd for n in inst]
    return ('cpufreq_set_cur_state', (cd, max([x for x in t if x != emu.M64] or [0])))

# ---- GPU: the real clock locks, the owner allows the highest ------------------
ctx, kb = k.alloc(0x300), k.alloc(0x2000); k.w64(PKBDEV, kb); k.w64(kb + 0x1d50, ctx)
gtab = 0xffffffc0013414e0 if k.r32(0xffffffc0013414e0) > 852 else 0xffffffc001341900
MHZ = [k.r32(gtab)]
while MHZ[-1] > 266: MHZ.append(k.r32(gtab + 48 * len(MHZ))); assert len(MHZ) < 20
rows = len(MHZ)
k.w64(ctx + 0x60, gtab); k.w32(ctx + 0x68, rows); k.w32(ctx + 0x6c, 3); k.w(ctx + 0x90, 1, 'B'); k.w(ctx + 0x135, 1, 'B'); k.w32(ctx + 0x118, MHZ[0]); k.w32(ctx + 0x120, 266)
for i, x in enumerate((544, 350, 266, 266, 266)): k.w32(ctx + 0x138 + 4 * i, x)
k.w32(CAP, MHZ[0]); k.w32(ctx + 0x10c, 772)
k.hook('gpu_set_target_clk_vol', lambda mhz, *a: k.w32(ctx + 0x10c, mhz) or 0)
k.hook('gpu_get_debug_level', lambda *a: 9); k.hook('gpu_check_trace_code', lambda *a: 0)
k.hook('blocking_notifier_call_chain', lambda chain, ev, d, *a: ('gpu_tmu_notifier', (0, ev, d)) if chain == 0xffffffc0015301a0 else 0)

T = [30, 30, 30, 30]; delay = [50]; hotplug = []
k.hook('cal_tmu_read', lambda d, i, *a: T[i])
k.hook('check_switch_ipa_on', lambda *a: 0)
k.hook('mod_delayed_work_on', lambda cpu, wq, w, ticks, *a: delay.__setitem__(0, ticks) or 0)
def cores(out, *a): online[1] = not out & 1; hotplug.append(out & 1); online[1] and policy_update(4) and k.w32(policy[1] + 0x2c, user[1]); return 0
k.hook('cluster1_cores_hotplug', cores)
ticks = 5000
def look():
    k.w64(JIFFIES, ticks); k.call('thermal_zone_device_update', tz)
def limits(): return [k.r32(policy[c] + 0x2c) // 1000 if online[c] else 0 for c in range(2)]
def gpu_max(): return k.r32(ctx + 0x98) or MHZ[0]

# ---- the model -------------------------------------------------------------
def volt(c, f): return (.63 + .37 * (f / 1500) ** 1.6, .64 + .4475 * (f / 2100) ** 1.7)[c] if f else 0
def gvolt(f): return .75 + max(0, f - 544) * .35 / 508
def power(lim, gpu, cpu_load, gpu_load, tc, tg):
    leak = lambda t, v: .25 * math.exp((min(t, 140) - 60) / 35) * math.exp((v - 1) / .15)
    c = cpu_load * (1.3 * lim[0] / 1500 * volt(0, lim[0]) ** 2 + 5.6 * lim[1] / 2100 * volt(1, lim[1]) ** 2) + (leak(tc, volt(1, lim[1])) if lim[1] else 0)
    g = gpu_load * 4.1 * gpu / 772 * (gvolt(gpu) / .8625) ** 2 * .75 + leak(tg, gvolt(gpu)) * .5
    return c, g
def run(what, cpu, gpu, secs, body=0, burst=None, own=(1500000, 2100000), gpu_own=None, reset_every=None):
    global ticks
    import random
    rnd = random.Random(7); user[:] = own; k.w32(CAP, gpu_own or MHZ[0]); someone_writes_scaling_max()
    # cool down first
    for _ in range(400):
        T[:] = [40] * 4; ticks += 2; look()
    assert limits() == [own[0] // 1000, own[1] // 1000] and gpu_max() == MHZ[0], (limits(), gpu_max())
    R, TAU = (2.6, 3.4, 5.5), (.04, 1.6, 140.)
    fc = fg = 0.; pk = 0.; bd = float(body); tc = tg = 30. + body
    due, last, peak, peakg, big, gm, n, steps, low = 0, T[:], 0, 0, 0, 0, 0, 0, [9999, 9999, 9999]
    was, first, looks, late = None, None, 0, []
    for ms in range(secs * 1000):
        on = 1 if burst is None else (ms // burst) % 2 == 0
        lim, gf = limits(), min(gpu_max(), gpu_own or MHZ[0])
        c, g = power(lim, gf if gpu else 266, cpu if on else .05, gpu if on else 0, tc, tg)
        fc += (c * R[0] - fc) * .001 / TAU[0]; fg += (g * R[0] - fg) * .001 / TAU[0]
        pk += ((c + g) * R[1] - pk) * .001 / TAU[1]; bd += ((c + g) * R[2] - bd) * .001 / TAU[2]
        tc, tg = 30 + fc + pk + bd, 30 + fg + pk + bd; assert tc < 135 and tg < 135, what + ': runs away'
        now = [int(tc - 2), int(tc), int(tg), int(tc - 6)]
        irq = any(a < w <= b for a, b in zip(last, now) for w in WAKE); last = now
        if irq or ms >= due:
            ticks += max(1, (ms - getattr(run, 'at', ms)) // 10); run.at = ms; T[:] = now; look(); looks += 1
            due = ms + delay[0] * 10 + rnd.randrange(10)
        if reset_every and ms % reset_every == 0: someone_writes_scaling_max()
        x = limits() + [gpu_max()]
        if x != was:
            steps += was is not None
            if first is None and was is not None: first = ms
            was = x
        low = [min(a, b) for a, b in zip(low, x)]
        peak, peakg = max(peak, tc), max(peakg, tg)
        if ms >= secs * 500: big += lim[1]; gm += gf; n += 1; late.append(max(tc, tg))
    run.at = 0
    print('%-34s CPU to %5.1f GPU to %5.1f, second half %5.1f to %5.1f | big cores %4d MHz on average, never below %4d | GPU %4d, %4d | first after %s s, %.1f changes/s, %d looks/s'
          % (what, peak, peakg, min(late), max(late), big / n, low[1], gm / n, low[2], '%.1f' % (first / 1000) if first else '-', steps / secs, looks / secs), flush=True)
    return peak, peakg, big / n, gm / n, low, steps, hotplug[:]

print('new throttling' if NEW else "Samsung's throttling", 'stages', TAB, 'wake-ups', WAKE)
CASES = [('all cores, cool phone', 1, 0, {}),
         ('all cores, warm phone', 1, 0, dict(body=25)),
         ('half load', .45, 0, dict(body=10)),
         ('1 s work, 1 s rest, warm', 1, 0, dict(body=25, burst=1000)),
         ('GPU at its highest step', .12, 1, {}),
         ('game: GPU and half the CPU, warm', .5, 1, dict(body=15)),
         ('owner stays at 1704 / 1200 MHz', 1, 0, dict(body=40, own=(1200000, 1704000))),
         ('an app rewrites the limit, 0.1 s', 1, 0, dict(body=25, reset_every=100)),
         ('owner stays at 852 MHz GPU', .12, 1, dict(body=20, gpu_own=852))]
if not NEW: CASES = [c for c in CASES if 'gpu_own' not in c[3]]
def case(c):
    r = run(c[0], *c[1:3], 60, **c[3])
    uv, n = k.r64(0xffffffc00106a360 + 48), k.r32(0xffffffc00106a360 + 64)
    assert not any(k.u.mem_read(uv, 4 * n)), 'writes into the GPU voltages'
    if NEW:
        assert r[0] < 101 and r[1] < 99 and not r[6], c[0]
        assert c[0] != 'half load' or not r[5]
import multiprocessing
with multiprocessing.get_context('fork').Pool(4) as pool: pool.map(case, CASES, chunksize=1)
if NEW: print('ALL PASSED')
