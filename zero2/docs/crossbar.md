# The crossbar between CPU, GPU and RAM

Written on 29 December 2026 for Insomniac Kernel Zero 3. **[E]** means checked in the emulator with the kernel's own code, **[S]** read in Samsung's source or the image, **[?]** not known.

Everything that the CPU and the GPU read from or write to the RAM passes one block, which Samsung's source calls CCORE. Its clock is `aclk_ccore_532`. The RAM driver sets it, one entry per RAM speed **[S]**:

| RAM, MHz | 1812 and 1552 | 1264 | 1026 | 836, 635 | 543 | 416 |
|---|---|---|---|---|---|---|
| Crossbar, MHz | 532 | 468 | 400 | 334 | 266 | 200 |
| Source | CCI_PLL | MFC_PLL | BUS0_PLL / 4 | BUS1_PLL / 2 | CCI_PLL / 2 | BUS0_PLL / 8 |

So the RAM overclock of version 2 never got a faster road.

## It is the limit

Measured on the phone with `lab/bus/buslab`: GPU at 772 MHz, CPU at 1600 / 1200, all settings in turns, 8 rounds, every copy compared with the original, no wrong data. Changes against RAM 1812 and crossbar 532:

| | RAM 1812, crossbar 532 | Crossbar 468 (-12.0 %) | Crossbar 400 (-24.8 %) | RAM 1552 | INT buses 560 instead of 400 |
|---|---:|---:|---:|---:|---:|
| GPU read | 12.85 GB/s | -12.0 % | -24.8 % | 0.0 % | 0.0 % |
| GPU write | 10.03 GB/s | -11.5 % | -24.2 % | 0.0 % | 0.0 % |
| GPU copy | 7.67 GB/s | -7.8 % | -18.9 % | -5.5 % | +0.2 % |
| CPU read | 11.19 GB/s | -10.7 % | -23.3 % | 0.0 % | -0.3 % |
| CPU write | 10.62 GB/s | -11.2 % | -23.8 % | -1.5 % | +0.1 % |
| CPU copy | 17.01 GB/s | -6.0 % | -16.7 % | -7.9 % | -0.2 % |
| CPU delay | 218.2 ns | +3.1 % | +7.6 % | +0.7 % | +0.1 % |

**Reads and writes follow the crossbar one to one and hardly notice the RAM.** Copies need both. The INT buses do nothing for CPU and GPU, so they stay at Samsung's speeds.

## 668 MHz: fast, but not stable

BUS1_PLL runs at 668 MHz, so that speed needs no other PLL setting. In the same test it brought +23 % for GPU reads, +24 % for GPU writes, +13 % and +19 % for the CPU, with no wrong data. **3DMark Slingshot crashed with it every time**, six runs out of six:

| Time | Crossbar | GPU 772 at | Also | Slingshot |
|---|---|---|---|---|
| 18:38 | 668 | 819 mV | PC's USB port | restart |
| 18:44 | 668 | 830 mV | charger | got further, then switched off |
| 18:47 | 668 | 862.5 mV (Samsung's) | | froze |
| 18:51 | 668 | 862.5 mV | INT 400 or more, RAM held at 1812 | froze |
| 18:57 | 532 | 862.5 mV | RAM held at 1812 | passed |
| 19:04 | 668 | 862.5 mV | INT 560, RAM held at 1812 | froze |
| 19:08 | 668 | 862.5 mV | RAM controller at 937.5 instead of 900 mV | froze |
| 19:18 | **600** | 862.5 mV | INT 400 or more, RAM held at 1812 | **passed** |
| 19:31 | **600** | 862.5 mV | INT 400 or more, RAM held at 1812 | **passed** |
| 20:17 | **600**, from MFC_PLL as in this kernel | | INT free (100 MHz for 87 % of the time) | **passed** |
| 20:37 | **632**, from MFC_PLL as in this kernel | | INT free (100 MHz for 87 % of the time) | **passed** |

More voltage for the RAM controller didn't help, and neither did more for the INT buses. Which supply feeds the crossbar isn't known **[?]**. Once more, a clean memory test says nothing about 3DMark.

**632 MHz is the speed of this kernel.** 640 to 656 were not tried, so the edge of this phone is somewhere between 632 and 668 MHz, and how close 632 is to it isn't known **[?]**. Another chip may have less room.

## Where 632 MHz come from

The crossbar can choose between four PLLs. CCI_PLL (532) and BUS0_PLL are busy with other blocks all the time. The other two are switched off when nobody needs them:

- **BUS1_PLL (668)** was needed by somebody else for 41 % of a Slingshot run: the display, and the storage for 4 %. Slowing it down would slow them down. That was the first try, and it was dropped for this reason.
- **MFC_PLL (468)** is made for the video decoder. It is the one that this kernel borrows. Who else uses it:

| | When |
|---|---|
| Storage: `sclk_phy_fsys1_26m`, 26 MHz for its link | A few times per second, about 3 % of the time. The bootloader has set this, so it is in none of Samsung's tables |
| The display's scalers (VPP) | INT 266, 200 and 100 |
| Video codec, scaler (MSCL) | INT 560 and 550 |
| Camera and image processor | Some of their speeds |
| The crossbar itself | RAM at 1264 MHz |

**None of them ever gets another speed than Samsung's 468 MHz.** Before Linux uses a PLL, it has to switch it on. The kernel does this at that point, under the lock that Linux holds anyway:

1. The crossbar goes to CCI_PLL, 532 MHz.
2. MFC_PLL is set back to 468 MHz, and the kernel waits until it is steady.
3. Only now the block that asked gets its clock.

When the last user has switched it off, the crossbar takes it again, about 30 µs later. If the PLL doesn't get steady within 200 µs, the crossbar stays at 532 MHz and tries again later. This only happens while the RAM runs at its highest speed.
In the RAM driver's own books the crossbar stays at 532 MHz from CCI_PLL, so Samsung's code needs no other change.

**The display's scalers** would keep the PLL busy most of the time, so they use CCI_PLL now, with 266, 177 and 133 MHz instead of 234, 156 and 117. For that, INT 266, 200 and 100 get the voltage of the next higher step, at most 50 mV more.
Samsung runs the scalers at 266 MHz with exactly that voltage at INT 334.

In the Slingshot run of 20:37 the crossbar had its 632 MHz for **97.8 %** of the time that the RAM was at 1812 MHz. The storage took the PLL for 2.1 % of the run, 478 requests in 283 seconds counting everybody. The run of 20:17 had 93.7 %, with a first version that took up to 50 ms to take the PLL back.
Both runs used the module. The kernel has the same steps in its own code, and its share hasn't been measured yet.

## Traps

- **What the bootloader sets is in none of Samsung's tables.** The storage was missing twice in the list made from the source. `lab/bus/crosswatch` and `crossbar.c` look on the running phone who uses a PLL.
- `vpp_get_int_freq()` reads the scalers' speeds from the table that the clock driver uses, to find the INT speed that the screen needs. This screen needs 127 MHz: 117 is too slow, 133 isn't. With the new numbers it would have let INT fall
  to 100, so it keeps Samsung's **[E]**.
- A PLL's `clk->hw` is not its entry in `exynos7420_pll_clks[]`, because the driver wraps it in a `clk_composite`. An earlier version of the patch missed that and would never have given the PLL back **[E]**.
- Samsung's source sets 468 MHz as 24 MHz × 234 / 6 / 2, the bootloader as 24 × 117 / 3 / 2. The kernel accepts both and keeps the divider.

## How it was checked

`kernel/clktree.py` lets the kernel register its own 972 clocks in the emulator, and `kernel/world.py` runs Samsung's own code for INT, RAM and the power domains on them. `kernel/phones.py` gives the same orders to this kernel and to one without the crossbar and
compares all clocks after every step. Every single write to a register is checked too: the crossbar is never above 532 MHz while the RAM is below its highest speed, no scaler is faster than its voltage allows, and the storage has 26 MHz or nothing.
Random orders, each of the 72 switches that can choose MFC_PLL by itself, a PLL that never gets steady, and sleep.

| | |
|---|---|
| `kernel/mif/bake_crossbar.py`, `cave_crossbar.S` | The patch, 716 bytes of new code |
| `kernel/mif/emu_crossbar.py` | The checks above |
| `lab/bus/crossbar.c` | Module. On this kernel it only measures: for how much of the time the crossbar had its full speed, and who used the PLL. On version 2 it does what this kernel does, with 600 to 656 MHz to choose from |
| `lab/bus/buslab.c` | The speed test above |
| `lab/bus/crosswatch.c` | Who uses BUS1_PLL |

```sh
adb push crossbar.ko /data/local/tmp/
adb shell "su -c 'insmod /data/local/tmp/crossbar.ko; echo 632 > /proc/crossbar'"
# play something, then:
adb shell "su -c 'cat /proc/crossbar'"
```
