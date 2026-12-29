# Source of Insomniac Kernel Zero 2 and 3

Patches for the kernel and device tree of version 1 (GPU772). Every script compares each place with what must be there before it changes anything, so any other kernel is refused.

| | |
|---|---|
| `lab/patch_lkmauth.py` | One instruction: root can load kernel modules that Samsung didn't sign |
| `kernel/mif/` | The RAM: 1812 MHz step, both 1464 MHz limits, start script, zip packer |
| `kernel/mif/ssrm.rc` | The part of the start script that takes the GPU and CPU limits away from Samsung's heat service |
| `kernel/mif/*crossbar*` | Version 3: the crossbar between CPU, GPU and RAM at 632 instead of 532 MHz |
| `kernel/gpu/` | The GPU: 872, 904 and 940 MHz, voltages, `/sys/kernel/gpu` |
| `kernel/heat/` | Gradual throttling |
| `kernel/test_zip.py`, `kernel/*/emu_*.py` | Checks that run the kernel's own code in an emulator, and the installer on boot images in files |
| `lab/gpu/` | `gpulab`: tries GPU speeds and voltages on the phone and proves the speed |
| `lab/bus/` | Measures the crossbar on the phone, and what the CPU and GPU get out of it |
| [docs/crossbar.md](docs/crossbar.md) | The crossbar: every test, how it works, traps |
| [docs/gpu-and-heat.md](docs/gpu-and-heat.md) | Every GPU test on the phone, voltages, throttling, open questions |

How to build and check it: [BUILDING.md](../BUILDING.md).

## The RAM step in short

On the Exynos 7420 the kernel alone switches the RAM's clock, so no bootloader has to change.

- **1812 MHz takes the first place in the speed list**, 1552 MHz the second. Samsung's 1464 MHz is gone, everything below is unchanged. The PLL runs at 3624 MHz (24 MHz × 453 / 3), and the timings are Samsung's 1552 MHz ones, worked out again for the shorter clock.
- **Voltage alone did very little.** The bootloader sets the signal delays for 1552 MHz, and at higher speeds the data arrives too early or too late for them. With 6 more delay steps for writing and 3 for reading, on every line, speeds up to 1920 MHz ran clean in memory tests. The kernel changes the delays while the RAM runs from its second PLL. Changing them at any other moment gives wrong data.
- **The memory controller gets 900 mV** at 1812 MHz. It has 837.5 mV at 1552 MHz on my phone. The RAM chips' own voltage stays at Samsung's 1.1 V.
- **Two limits of Samsung are lifted:** 1464 MHz whenever the GPU runs at 700 MHz or more, and 1464 MHz from RAM heat level 4. The heat limit starts at level 6 now and goes to 1552 MHz. The faster refresh for warm RAM is untouched.
- **For sleep** the RAM goes back to 1552 MHz, because the bootloader wakes it at that speed.
- **1856 and 1872 MHz** were clean in terabytes of memory tests and still crashed in 3DMark. So a memory test is not enough.

License: GPL-2.0, like the kernel, see [LICENSE](LICENSE).
