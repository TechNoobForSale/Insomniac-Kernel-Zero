# The GPU above 852 MHz, and gradual throttling

Written on 26 December 2026 for Insomniac Kernel Zero 2, which joins Inferno's RAM step with this. **[E]** means checked in the
emulator with the kernel's own code, **[S]** read in Samsung's source or the image, **[?]** estimated. The first build started on the
phone on 26 December at 18:46 and read back 1812 MHz RAM at 900 mV.

**Where it ended:** 852 MHz stays the highest GPU speed that passes 3DMark on the test phone. 872, 904 and 940 MHz all fail there and stay
in the kernel for other phones to try. **It isn't known whether this phone is the problem or whether there is a wall that stops
every S6 edge+.** For the phone: its chip is one of the weakest grades, and its battery is worn. For a wall: 852 MHz runs at 875 mV, and 872 MHz fails at 950. That is 75 mV
more for 20 MHz and still not enough, while Samsung's curve asks for about 16 mV. A weak chip alone gets steeper, it doesn't usually stop
like that. The owner also found the higher steps more stable at lower temperatures, which speaks for a physical limit and against a fault in the code:
more voltage adds heat, and heat takes the gained speed away again **[?]**. Another suspect is the timing of the GPU's own memories, which is fixed at
a slow setting (below) **[?]**. Only other phones, or a test of that setting, can tell.

## Results on the phone

26 December, `lab/gpu/gpulab`, RAM held at 1552 MHz, ASV group 7 chip:

| Time | Speed and voltage | Result |
|---|---|---|
| 18:47 | 940 MHz, 1000 mV | One wrong pixel after about 1 s, blue off by one (`ab` read `aa`), 49 °C |
| 18:49 | 852 MHz, 925 mV | Clean for 60 s, 1848 pictures, arithmetic +10.1 % (+10.4 % expected), 75 °C |
| 18:51 | **940 MHz, 950 mV** | **Clean for 30 s, 1002 pictures, arithmetic +22.1 % (+21.8 % expected)**, 78 °C |
| 18:52 | 1052 MHz, 950 mV | The GPU hung within 3 s |
| 18:54 | 1052 MHz, 1000 mV | The GPU hung within 3 s |
| 18:55 | 1052 MHz, 975 mV | The GPU hung at once |
| 18:56 | **940 MHz, 925 mV** | **Clean for 30 s, 1008 pictures, arithmetic +21.0 %**, 76 °C. The same voltage as 852 MHz |
| 18:57 | 1052 MHz, 975 mV again | The whole phone froze |
| 19:14 | 972 MHz, 950 mV | 9 wrong pixels after 6 s, off by one, 62 °C |
| 19:14 | 972 MHz, 975 mV | 319 wrong pixels at once, off by one, 47 °C |
| 19:30 | 940 MHz, 925 mV, RAM at 1812 MHz, 3DMark Slingshot | **Froze in graphics test 2.** GPU or RAM not known: 1812 MHz had no 3DMark pass before |
| 19:34 | 940 MHz, 950 mV, RAM at 1812 MHz, 3DMark Slingshot | **Froze again** |
| 19:45 | 940 MHz, 950 mV, RAM at **1552 MHz**, 3DMark Slingshot | **Crashed again, so it's the GPU, not the RAM** |
| 19:49 | 940 MHz, 975 mV, 3DMark Slingshot | Froze at a similar point and temperature |
| 19:55 | 904 MHz, 925 mV (beta 5), RAM at 1812 MHz, 3DMark Slingshot | Got further, then froze. More voltage wasn't tried: above 900 mV the phone gets very hot (owner) |
| 19:58 | 872 MHz, 900 mV (beta 5), RAM at 1812 MHz, 3DMark Slingshot | **Froze too**, reset reason `DPON` = watchdog |
| 20:09 | **852 MHz, 887.5 mV (beta 5), RAM at 1812 MHz, 3DMark Slingshot** | **Passed**, with a slightly higher score from the faster RAM (owner; no numbers given). First 3DMark pass at 1812 MHz RAM. 875 mV had passed before, on the old kernel |
| 20:15 | 872 MHz, 925 mV (beta 5), RAM at 1812 MHz, 3DMark Slingshot | Froze, but **much further on than at 900 mV** |
| 20:21 | 872 MHz, 950 mV (beta 5), RAM at 1812 MHz, 3DMark Slingshot | **The phone switched off completely** and came back in offline charging. Not the usual freeze and watchdog restart. Cause open: the battery showed 60 % afterwards, but it is worn (81 % health, 3.34 V seen under load), so its voltage may have dropped too far. The RAM crashes of this phone looked like this as well. Not tested any further, by the owner's decision. 940 MHz at 975 mV needs about 14 % more GPU power by the estimate and only froze, so a fixed current limit is less likely |
| 20:29 | 852 MHz, 875 mV, RAM at 1812 MHz | Runs fine (owner, load not stated) |
| by 20:33 | 852 MHz, RAM at 1812 MHz, 3DMark | **Passed several times by now** (owner) |

- 940 MHz is real, by the arithmetic. 1052 MHz has never drawn a full test yet.
- **Sorted by speed × voltage, which is roughly the GPU's current, the results split cleanly** (852 MHz at 925 mV = 1):

  | Run | Current | Result |
  |---|---:|---|
  | 852, 925 mV | 1.00 | clean |
  | 940, 925 mV | 1.10 | clean |
  | 940, 950 mV | 1.13 | clean |
  | 972, 950 mV | 1.17 | 9 pixels after 6 s |
  | 940, 1000 mV | 1.19 | 1 pixel after 1 s |
  | 972, 975 mV | 1.20 | 319 pixels at once |
  | 1052, 950 to 1000 mV | 1.27 to 1.34 | hangs, freezes |

  At that point the limit looked like current, not speed. **3DMark didn't confirm it:** 872 MHz at 900 mV is below 1.00 in this
  table and froze, and 925 mV got further than 900. The order may still hold for these short tests. Leakage is left out.
- The other suspect for 1052 is the PLL, which Samsung's later code limits to 1000 MHz.
- **More voltage may be worse.** 940 failed at 1000 mV and was clean at 950. The owner suspected that and was right to try lower.
  The first `find` started at 1000 mV and gave up there, assuming that less voltage can only be worse. One failure is not a
  proof either: `gpulab map` counts errors at each voltage to tell a rare slip from a real upper limit.
- In the clean 940 run the kernel once reported 772 MHz. Not explained yet. `map` counts how often that happens.
- The battery went down to 3.34 V under this load.
- **Beta 2 had a bug, don't use it.** The voltage offsets of 12 steps reached into the memory of `kernel/heat/heat.c`, 40 bytes behind the start.
  `volt_table` showed 712.867, 711.066 and 705.011 mV for 350 MHz: the kernel's clock counter, taken off 700 mV. Beta 3 moved the
  heat guard's values, `bake_heat.py` refuses an overlap and both emulator tests look for one. Read back on the phone at 19:19: 350 MHz at
  700 mV, all twelve voltages as planned, RAM 1812 MHz at 900 mV.
- RAM: the owner takes 1812 MHz as the ceiling of this phone, since 1856 froze under a heavy 3D load.
- DevInfo Overlay shows the GPU's speed and load on this kernel (18:50).

- So 30 s clean in `gpulab` isn't enough, as with the RAM: 3DMark decides.
- **940 MHz is out for this phone:** 3DMark freezes at 925, 950 and 975 mV, at a similar point. So voltage alone isn't what it lacks.
- **Probably not a fault in the kernel patch.** 852 MHz passes on the same kernel, and 872 MHz gets much further with 925 mV than with
  900 mV, which a fault in the code wouldn't explain. No step above 852 MHz has passed 3DMark on this phone.
- **The test phone's chip is a weak one.** Its groups (boot log, 0 = worst, 15 = best): big cores 6, small cores 8, GPU 7, RAM
  controller 8. AnandTech's Exynos 7420 deep dive puts most chips at 10 to 11 and had seen no report below 6. Samsung gives this GPU
  925 mV at 852 MHz, a group 10 or 11 chip 887.5 or 875 mV. The voltages of 872, 904 and 940 MHz are set relative to each chip's
  own 852 MHz voltage, so typical phones may well run them. Nobody has tested that yet.
- **Price of 872 MHz** (estimate from speed x voltage squared, without leakage, against 852 MHz at 887.5 mV): 2.3 % more speed for
  about 11 % more GPU power at 925 mV and 17 % at 950 mV.
- **The timing of the GPU's own memories** (`G3D_EMA_RF2_UHD_CON`, SYSREG + 0x1224, value `mcs << 4 | 1`) may or may not be what stops the GPU at 852 MHz. The
  driver sets it with every speed change (`exynos_set_ema`), from fuses for 0.9, 0.8, 0.7 and 0.59 V. A fuse of 0 means Samsung's
  default: 1 from 700 mV up and 3 below, so 3 is probably the slow setting **[?]**. The test phone's fuses say 3 for 0.9, 0.8 and 0.7 V.
  All other memory timing fuses of this chip (big and small cores, INT, CAM) are 0.
  **It isn't special to this phone:** the [boot log of a Galaxy S6 SM-G920A](https://android.googlesource.com/platform/external/cpuinfo/+/935c29acef3c689e4ce720e12f1aa44ab96b9c5f/test/dmesg/galaxy-s6.log)
  shows the same 3, 3, 3 and 0, with GPU group 8 (852 MHz at 912.5 mV). Two of two known chips, so probably all of them. An earlier
  version of this text took it for a mark of the weak chip.
  [`lab/gpu/timing`](../lab/gpu/timing/README.md) is a module that changes it until the next restart, by default only from 900 mV up.
  **On the phone, 29 December:** the module loads, the register reads 3. 872 MHz at 925 mV was clean for 30 s in `gpulab` with timing 2 (942 pictures) and with 1 (948), both
  12.9 % faster than 772 MHz. Then 3DMark Slingshot at 872 MHz, 925 mV, timing 1, on a Quick Charge 3.0 charger: **the phone switched off** within about a minute and came back in offline
  charging. With timing 3 the same step had frozen and restarted instead, so this was a different failure, as at 950 mV on 26 December. The cause wasn't looked into: the battery (3.36 V under
  load minutes before) or the current limit of the GPU's supply are possible **[?]**.
  **29 December, about 20:40, 872 MHz once more** (owner, by eye): 900 mV crashes, 925 and 937 mV seem to run, but evenly spaced squares flicker now and then in the lower left of the screen.
  **The same squares then showed up at 772 MHz too**, so they are not a sign of 872 MHz being too fast. They stayed with the GPU at 772,
  the RAM at 1552 and the crossbar at 532 MHz, so no overclock causes them. They look the same in every run, same shapes and colours, and failing hardware
  doesn't repeat itself like that. So it is 3DMark or the GPU driver, not the chip.
  **The owner ended the test here. It stays unknown whether the timing is to blame or this GPU simply peaks at 852 MHz.** Still open: 872 MHz at 900 mV with timing 1, which draws less.
- The phone's GPU driver is **r15p0** (`drivers/gpu/arm/t7xx/r15p0` in Samsung's later sources), not t72x/r5p0. Samsung's power
  allocator (IPA) is active in it from 80 degrees, but it goes by the thermistor on the board, not by the chip, so it plays no part here.
- **What the log of the 904 MHz crash says** (`last_kmsg`, cut at 512 KB, so the 872 MHz crash isn't in it): last kernel line
  at 19:54:19, no panic, no error, bootloader running at 19:54:47 with `WDT_RST (0x1000000)` and 76/75/75/71 degrees. The chip
  stopped answering and the hardware watchdog restarted it. No `gpu temperature state` line, so Samsung's 98 degree stop never
  came. A bad pointer in the added code would have left a panic; a lock-up with interrupts off isn't excluded by the log, but
  none was found in a second reading of `heat.c`, `gpu_files.c` and `cave_gpu.S`.
- **Reset reasons** (`/proc/reset_reason`, the names are in Samsung's `sec_debug.c`): 3 `DPON` = watchdog (the GPU crashes),
  6 `PPON` = kernel panic (the RAM crashes of 25 December), 5 `MPON` = restarted by the keys. The bootloader's `PMIC_INT3 = 0x80`
  is there after every kind of restart, so it's no sign of an over-current stop.
- **Voltage estimate, not a measurement:** Samsung's curve rises 0.78 mV per MHz from 772 to 852 MHz on this chip. Continued from the
  owner's trimmed 852 MHz at 887.5 mV it gives about 903 mV for 872, 928 for 904 and 956 for 940 MHz. All failed runs except
  940 MHz at 975 mV were a few mV below that. The automatic voltage (CL-DVFS), which is off above 852 MHz, may move the GPU's
  voltage by 2 steps = 12.5 mV at most (boot log: `g3d:2 step`), so it isn't a big part of the difference.
- **How to tell the two crashes apart**, seen by the owner on this phone: after a GPU crash the picture stands still for a short while, then
  the phone restarts by itself to the splash screen with a very bright blue LED. After a RAM crash it switches off or stays frozen.
- **The heat guard works on the phone** (19:20, beta 3, a CPU load of about 5 s): 35 to 93 °C in 4 s, one step down from 2100 to 2000 MHz at the
  93 °C line, back at 2100 a second later. It was printed once per second, so the peak between two lines isn't known. The guard also
  steps down early when the temperature climbs fast. Where it settles in a long load is still open.

What else could stop the speed, read in the source:

- The GPU's memories have a timing margin setting (EMA) by voltage: from 900 mV up it is the same for 852, 940 and 1052 MHz **[S]**.
- On every power-off of the GPU the supply drops to 500 mV, on every power-on the driver waits at least 250 µs for the voltage
  **[S]**. That is enough time for the supply, but the speed isn't lowered meanwhile (`set_clock_to_osc` is empty on this chip), so
  pauses are tested separately in `map`.
- The GPU memories' own supply follows BUCK6 in the power chip, with an offset from the chip's fuses. Its highest voltage is not known **[?]**.

## The clock

- The GPU's PLL makes 24 MHz × M / 6 **[S]**, so the speeds are 4 MHz apart. Since beta 5 the new steps are 872 (M = 218),
  904 (226) and 940 (235). M / P / S and nothing else, so the speed is real if the PLL locks. Beta 1 had 940 and 1052, beta 2 and 3
  also 972 and 1004.
- 940 stays in as a lottery step for better chips. 972, 1004 and 1052 were taken out by the owner's decision, because the test phone fails there.
- 1052 MHz is 5 % above the 1000 MHz that Samsung's later code gives as the limit of this PLL type.
- Samsung's code waits for the lock without end. If the PLL can't do one of the new speeds, the patch sets it to 772 MHz
  after 1 ms and the kernel reports 772 **[E]**.
- The phone starts with 772 MHz as the highest speed. The owner picks more in an app (`max_clock`).

## The voltage

| MHz | Test phone (ASV group 7) | |
|---:|---:|---|
| 544 | 750 mV | |
| 600 | 781.25 | |
| 700 | 825 | |
| 772 | 862.5 | |
| 852 | 925 | Passes 3DMark at 887.5 mV, runs at 875 |
| 872 | froze in 3DMark at 900 and 925 mV, phone switched off at 950 mV | Beta 5: 12.5 mV over 852 MHz |
| 904 | froze in 3DMark at 925 mV | 25 mV over 852 MHz |
| 940 | clean at 925 and 950 for 30 s, froze in 3DMark at 925, 950 and 975 | 37.5 mV over 852 MHz (beta 1: 75, beta 3: 25) |
| 972 | wrong pixels at 950 and 975 | Taken out. Beta 3: 50 mV over 852 MHz |
| 1004 | never tested | Taken out. Beta 3: 75 mV over 852 MHz |
| 1052 | hangs up to 1000 | Taken out. 175 mV over 852 MHz, at most 1000 |

No default goes above 1000 mV. The first estimate, 993 to 1004 mV for 940 MHz, was too high.

- Samsung's device tree allows 1000 mV for this supply (BUCK6, `vdd_g3d`). The kernel never goes above that by itself. By hand,
  through `volt_table`, it takes up to 1100 mV, and the device tree's limit is raised for that.
- BUCK6 has an over-current limit. Samsung's driver (`s2mps15.c`) only mentions it in a workaround called "fix g3d ocp 6A", which it
  applies to some power chips together with 31.25 mV more. So the limit is probably about 6 A **[S, ?]**. At 1052 MHz and 1100 mV the
  GPU takes roughly 1.45 times the current and 1.75 times the power of 852 MHz at 925 mV **[?]**. A sudden switch-off or freeze
  under load can therefore be the supply, and then more voltage makes it worse.
  The workaround writes `0x86` to register `0xC0` of the power chip, if bit 5 of register `0x59` is clear **[S]**. What the value means isn't
  documented there. Nobody should raise a supply's current limit without knowing the coil and the board behind it.
- `vdd_g3d` reads 500 mV while the GPU is idle. That is Samsung's standby voltage (second register of BUCK6, switched by a pin) **[S]**.
- `get_match_volt()` returns the domain's highest voltage for a speed that isn't in the table, as with the RAM. The new steps
  set their own.
- Samsung's automatic voltage (CL-DVFS) runs in a small processor that knows eight levels. It is off for the new ones, and
  852 MHz is still its level 0 **[E]**.
- Chips with ASV table 12 stay at 700 MHz. Chips whose 852 MHz voltage makes no sense stay at 772 MHz, as in Kernel Zero **[E]**.

## Gradual throttling

Before: at 95 °C the big cores went from 2100 to 1704 MHz at once, then 1300 and 800, up to 17 changes per second in the model.
The GPU fell from any speed to 544 MHz. Samsung's own power allocator works from the skin sensor with a target of 90 °C and
practically never acts. It stays as it is.

Now (after the heat guard of [InsomniacQ63](https://github.com/TechNoobForSale/InsomniacQ63)):

| | CPU | GPU |
|---|---|---|
| Limit | 98 °C | 95 °C |
| Looks | every 20 ms from 8 °C below the limit, else every 0.5 s | the same |
| At the limit, or there in 0.1 s at the present climb | one speed step less, three if 3 °C above | one step less |
| 2 °C below | one step back every 0.2 s | the same |
| Lowest | big 800 MHz. Little cores lose a quarter as many steps, down to 400 MHz once the big ones are at 800 | 350 MHz |
| Full stops behind it | 101 °C 1300, 102 to 104 °C 800 MHz, big cores off at 103 °C (on again at 95) | Samsung's, from 98 °C |

It counts down from the speed the owner has set, and puts its cap back if an app rewrites the limits. The hardware still switches the phone off at 115 °C.

Results of `kernel/heat/emu_heat.py`: the kernel's code against a simple heat model. They compare the two methods and don't predict a phone.

| | Before | Now |
|---|---:|---:|
| Warm phone, all cores: big cores on average | 1724 MHz | 1783 MHz |
| Lowest | 1704 MHz | 1704 MHz |
| Cool phone, all cores | 1980 MHz | 2047 MHz |
| GPU at the top step, average / lowest | 1009 / 544 MHz | 1032 / 940 MHz |
| Game, GPU average / lowest | 604 / 544 MHz | 761 / 700 MHz |

**The RAM's own limit** is at heat level 6 now (level 5 in Inferno 1.0, 4 in Samsung's kernel). By the LPDDR4 standard's list, as an Etron data sheet prints it, levels 5 and 6 both ask
for four times the refresh, 6 also for slower timings, and 7 means above the allowed temperature. Four times the refresh is what the kernel gives at both.

## Samsung's own heat service caps the GPU too

On 26 December at 20:48 the GPU sat at 544 MHz in 3DMark's graphics test 2 with 100 % load and only 62 °C. The kernel names who holds a cap, in
`/sys/devices/14ac0000.mali/dvfs_max_lock_status`: `[0:0][1:544][2:0][3:0][4:0]`.

| Slot | Who |
|---:|---|
| 0 | `heat.c`, or Samsung's hard stops from 98 °C |
| 1 | The file `dvfs_max_lock`: apps, and **SSRM**, Samsung's heat service in the ROM |
| 2 | The power allocator (IPA) |
| 3 | Boost |
| 4 | PM QoS |

It was SSRM. It goes by the temperature of the phone's body, not of the chip: its log showed `AP = 560, PST = 554` (tenths of a degree) shortly before, and it held the big cores
at 1500 MHz as well (`SIOP_ARM_MAX`). It is part of the ROM, so every kernel has it. **A long benchmark on a warm phone can
therefore run at 544 MHz without saying so.** Check the slots, or `time_in_state` before and after. How much of the passes above ran capped isn't known.
At 20:50 `time_in_state` stood at 114 s for 852 MHz and 72 s for 544 MHz, for all runs since its last reset together, some of them on the `Static` governor. The battery had only 30.1 °C then.

**20:57, with the limit lifted by hand and the file locked:** 282 s at 852 MHz, 11 s at 772, 0.3 s at 544, 46 s at 266, all lock slots 0, battery 31.3 °C, and no freeze. So 852 MHz with 1812 MHz RAM
holds without SSRM's help. The log had no line about the blocked file (`logcat`, 20:56), so the lock causes no log spam.

**Kernel Zero 2.0.0 takes both limits away**, 30 seconds after the boot, in the start script of the RAM ([`kernel/mif/ssrm.rc`](../kernel/mif/ssrm.rc), `pack.sh --no-ssrm`). SSRM runs inside Android's
`system_server`, so it can't be stopped by itself. It writes as the user `system`, and the ROM's start scripts open two files for that user: `dvfs_max_lock` (GPU) and `/sys/power/cpufreq_max_limit`
(CPU) **[S]**. The script gives both back to root and then writes "no limit", 0 for the GPU and -1 for the CPU. The kernel's handlers accept both values: read in the source for the GPU, in the
source and the compiled kernel for the CPU **[S]**. That SSRM's CPU limit goes through this file is the likeliest way, but not seen on the phone yet **[?]**.

- What stays: `heat.c`, Samsung's hard stops, the hardware's 115 °C, and SSRM's limits for charging and the screen.
- What goes: the only limit that looked at the outside of the phone. Very likely also the CPU limit of Samsung's power saving mode **[?]**.
- Root apps can still set limits in both files.

The governor `Static` in the driver is a test governor: it walks up and down through all speeds, whatever the load. Not for benchmarks.

## Apps that don't see the GPU

[Scene](https://github.com/helloklf/vtools) reads `/sys/kernel/gpu/gpu_busy` and `gpu_clock`. Samsung has these in its later
kernels but not in this one, whose numbers are under `/sys/devices/14ac0000.mali/`. The patch adds the two files in Samsung's format. DevInfo Overlay is closed source and very likely
reads the same ones **[?]**.

Samsung's later folder also has files that set speeds. They are left out on purpose: hKtweaks knows them too and takes the first
place it finds, so it could end up with the wrong ones. It doesn't use the two that are there (checked in `GPUFreqExynos.java`).
