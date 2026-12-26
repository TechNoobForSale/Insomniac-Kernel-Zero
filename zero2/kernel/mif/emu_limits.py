"""The part of emu_bake.py for a kernel built with --limits: Samsung's speeds, and the moved heat rule."""
FREQ = [r64(VA['opp'] + 24 * i + 8) for i in range(13)]
assert FREQ[:4] == [1552000, 1464000, 1264000, 1026000] and r64(0xffffffc001547b90) == 1552000
assert r64(0xffffffc000205000 + 0x113c830) == 0                          # GPU at 700 MHz and more: no limit
HEAT = 0xffffffc001542758
w32(DATA + 0x11c, 837500); w64(DATA + 0x120, 1552000); w64(HEAT + 0xa0, 0); w32(HEAT + 0x98, 500)
CAP = {1: 1552000, 2: 1552000, 3: 1552000, 4: 1552000, 5: 1552000, 6: 1464000, 7: 1464000}
REFRESH = {1: 0x300174, 2: 0x1800ba, 3: 0xc005d, 4: 0x6002e, 5: 0x30017, 6: 0x30017, 7: 0x30017}      # Samsung's
for level in (1, 2, 3, 4, 5, 6, 7, 6, 5, 4, 3, 1):
    S['heat'] = level; run(sym['exynos7_devfreq_thermal_monitor'], HEAT); assert not held
    got = r64(HEAT + 0xa0)
    assert got == CAP[level], (level, got)
    assert all(regs[0x10800030 + i * 0x100000] == REFRESH[level] for i in range(4)), level
    print('heat level %d: at most %d MHz' % (level, got // 1000))
print('ALL PASSED')
