# Insomniac Kernel Zero

A modified kernel for the Samsung Galaxy S6 edge+ **SM-G928F** (ZEN LTE EUR, Exynos 7420) on Samsung-based **Android 7 Nougat** ROMs. I made it for my own phone, to fix the flaws of the SmokkieROM V4 kernel and to see how far this chip goes.

**Version 3** speeds up the crossbar, the one road that everything between the CPU, the GPU and the RAM has to take, from 532 to **632 MHz**. It was the real limit: with the RAM of version 2, at a real **1812 MHz** instead of 1552, only copies got faster. Reads and writes stayed the same, because the crossbar was full.

Everything else is version 2: the faster RAM, gradual throttling, and an AnyKernel zip that keeps your ROM's own ramdisk and Magisk, so SmokkieROM is not required.

**Download:** [latest release](https://github.com/TechNoobForSale/Insomniac-Kernel-Zero/releases/latest). Read [INSTALL.md](INSTALL.md) first and back up Boot.

> **Tested on one phone.** An overclock that is stable on mine can crash yours or corrupt data. Do the [test](INSTALL.md#test-your-phone) before you trust it.

## What it does

| | Samsung / SmokkieKERNEL | Zero 3 |
|---|---|---|
| Crossbar between CPU, GPU and RAM | 532 MHz | **632 MHz (+18.8 %)** while the RAM runs at 1812 MHz |
| RAM | 1552 MHz, held at 1464 MHz as soon as the GPU runs at 700 MHz or more | **1812 MHz (+16.8 %)**, also in games |
| GPU | 772 MHz, plus an 800 MHz entry that never worked | 852 MHz, plus **872, 904 and 940 MHz to try your luck** |
| Big cores | 2100 MHz | 2100 MHz, up to 2496 MHz after an explicit unlock |
| Small cores | 1500 MHz | 1500 MHz, up to 2000 MHz after an explicit unlock |
| CPU heat limit | See [THERMALS.md](THERMALS.md) | 98 °C, one speed step at a time |
| Limits of Samsung's heat service (SSRM) | GPU down to 544 MHz and big cores to 1500 MHz on a warm phone | **Off**, the kernel's own heat limits stay |
| Voltages | Fixed | CPU, GPU and RAM controller adjustable per speed |

- **No boot depends on an overclock.** The RAM starts at 1552 MHz and the crossbar at 532. Both go up 30 seconds after Android has booted, and one [adb command](INSTALL.md#test-your-phone) in that time stops it, even without root. The GPU is limited to 772 MHz until you allow more in an app such as hKtweaks.
- **The speeds are real.** The RAM clock was checked with the PLL registers, a delay line in the chip and copy speed. In the lab, 1808 MHz copied 12 % more per second than 1552 MHz (11.3 against 10.1 GB/s). 940 MHz on the GPU was checked with arithmetic that runs only inside the GPU.
- **Nothing else runs slower for the crossbar.** It borrows the clock source of the video decoder while nobody uses it. As soon as the storage, the camera or the decoder wants it, the source goes back to Samsung's speed first, and the crossbar takes its normal 532 MHz until they are done. In 3DMark that was only about 2 % of the time, nearly all of it for the storage. [How it works](zero2/docs/crossbar.md).
- **Samsung's heat service no longer slows the phone down.** SSRM is part of the ROM and goes by the temperature of the board. On my phone it held the GPU at 544 MHz with the chip at only 62 °C. The price: nothing watches the outside of the phone any more, so it gets hotter in long games, see [THERMALS.md](THERMALS.md#samsungs-heat-service-ssrm).
- The RAM drops to 1552 MHz only at the RAM's own heat level 6. Samsung already cuts it to 1464 MHz at level 4. The faster refresh for warm RAM stays as Samsung made it.
- `/sys/kernel/gpu/gpu_busy` and `gpu_clock` exist now, so DevInfo Overlay shows the GPU's load and speed. Scene reads the same files.
- Voltages can be set from 150 mV below to 100 mV above the default, in steps of 6.25 mV, within the limits of each supply. By default nothing is undervolted.

### What the crossbar brings

I measured how fast the GPU and the CPU reach the RAM, with everything else the same:

| | RAM 1552 instead of 1812 MHz | Crossbar 468 instead of 532 MHz | Crossbar 668 instead of 532 MHz |
|---|---:|---:|---:|
| GPU read | 0.0 % | -12.0 % | **+23.1 %** |
| GPU write | 0.0 % | -11.5 % | **+23.9 %** |
| CPU read | 0.0 % | -10.7 % | **+13.4 %** |
| CPU write | -1.5 % | -11.2 % | **+18.8 %** |

So reads and writes follow the crossbar and hardly notice the RAM. 632 MHz itself hasn't been measured yet, but it should land a bit below the last column, whose 668 MHz turned out to be too fast for 3DMark. More bandwidth is not the same as more fps: at 600 MHz the GPU score of 3DMark didn't change, and the CPU score went up a little. All numbers are in [the notes](zero2/docs/crossbar.md).

## How stable is it?

**The crossbar at 632 MHz** passed 3DMark Slingshot on my phone at the RAM controller's normal 900 mV, and 600 MHz passed it three times. That was with a kernel module that does the same as this kernel. What the kernel itself has gone through is in [VALIDATION.md](VALIDATION.md). 668 MHz was my first try and would have been even better, but it crashed 3DMark every time, six runs out of six, also with more voltage. I didn't try anything between 632 and 668, so I don't know how much room is left above 632. Your chip may have less than mine.

On my phone, 852 MHz on the GPU (at 887.5 mV) together with 1812 MHz RAM passed 3DMark Slingshot several times. In the last run, with the limits of Samsung's heat service off, the GPU spent 282 seconds at 852 MHz and less than a second at 544. The step before it, 1792 MHz, had passed Slingshot Extreme and daily use. 1812 MHz is new, so it hasn't had weeks of use yet.

**And my chip is a bad one.** Samsung grades every chip at the factory from 0 (worst) to 15 (best):

| | My phone | Typical |
|---|---:|---:|
| Big cores | 6 | 10 to 11 |
| Small cores | 8 | 10 to 11 |
| GPU | 7 | 10 to 11 |
| RAM controller | 8 | 10 to 11 |

The typical values are from [AnandTech's Exynos 7420 deep dive](https://www.anandtech.com/show/9330), which had not seen a report of any chip below 6. So if 1812 MHz holds on this one, there is a fair chance that it holds on yours, as my chip's bin is one of the worst out there on 7420.

### 872, 904 and 940 MHz

**None of these three passes 3DMark reliably on my phone.** I tried 872 MHz at 900, 925 and 950 mV, 904 at 925 mV, and 940 at 925, 950 and 975 mV. Most runs froze and restarted the phone, and one switched it off. On 29 December 872 MHz seemed to run at 925 and 937 mV, while 900 mV still crashed. That is too little to call it stable.

**I don't know why.** It looks like a physical wall. 852 MHz runs at 875 mV, 872 MHz has failed even at 950, and the higher steps hold longer when the phone is cool. But it is uncertain whether my phone is the problem, with its weak chip and aged battery, or whether there is a wall that I haven't noticed and that stops every S6 edge+. Only other phones can answer that. The three steps are in the kernel for that reason, and their voltages start from your own chip's 852 MHz voltage, so a better chip gets less. If one of them passes for you, please open an issue with your ASV group, the voltage and the benchmark. All results are in [zero2/docs/gpu-and-heat.md](zero2/docs/gpu-and-heat.md).

**It is unknown whether the timing of the GPU's own memories is the culprit, or whether my GPU simply peaks at 852 MHz.** Samsung's default for that timing is 1 from 0.7 V up, but my chip is fused to 3, probably the slower and safer setting. So is the only other S6 whose boot log I found, so it doesn't seem special to my phone. I tried it with a [small module](zero2/lab/gpu/timing/README.md): 872 MHz at 925 mV with timing 1 was clean in a short test, but 3DMark switched the phone off, and I stopped there. That doesn't prove anything either way, because the power supply could have been the reason. This kernel doesn't touch the timing. Details are in [the notes](zero2/docs/gpu-and-heat.md), for anyone who wants to go on.

## Good to know

- **Samsung's check for kernel modules is off**, so root can load modules that Samsung didn't sign. If you don't want that, build it without `patch_lkmauth.py`, see [BUILDING.md](BUILDING.md).
- The fast RAM step is only switched on for Samsung RAM with 6 or 8 Gb dies. Other RAM stays at 1552 MHz. Some chips are fused by Samsung for 1464 MHz or less. Those get 1264 MHz at most here and are better off with version 1.
- **Don't restore voltage profiles from another kernel.** The lists of speeds have changed, so values can land on the wrong speed. Don't let an app apply overclocks at boot either.
- ROMs other than SmokkieROM V4 are allowed by the installer but untested on a real phone. It has been tested against simulated ones.
- Long sleep and screen-off music have not been measured with the faster RAM and crossbar.
- High overclocks, voltages and temperatures can cause instability, data loss or damage. No warranty.

## Source code

The exact source tree of SmokkieKERNEL v2 is not available. Zero is a set of patches to that kernel's binary, and this repository contains all of them: versions 2 and 3 in [zero2/](zero2/), version 1 in the main folder. **It does not contain the complete corresponding kernel source.** I welcome verifiable information about it. The kernel is GPL-2.0, and providing patches doesn't replace its source requirements. [PROVENANCE.md](PROVENANCE.md) has the details and [BUILDING.md](BUILDING.md) shows how to rebuild the zip byte for byte.

| | |
|---|---|
| [INSTALL.md](INSTALL.md) | Installation, the test, way back |
| [THERMALS.md](THERMALS.md) | Heat limits |
| [VALIDATION.md](VALIDATION.md) | What was checked, and what wasn't |
| [zero2/](zero2/) | Source of versions 2 and 3: RAM, crossbar, GPU, throttling, test tools |
| [zero2/docs/crossbar.md](zero2/docs/crossbar.md) | The crossbar: every test, how it works, traps |
| [zero2/docs/gpu-and-heat.md](zero2/docs/gpu-and-heat.md) | Every GPU test, the voltages, the throttling |

## Credits

- **Samsung** and the Linux and Android kernel contributors for the Exynos 7420 kernel.
- **Smokkiekinz** for SmokkieROM and SmokkieKERNEL. The [original XDA thread](https://xdaforums.com/t/rom-kernel-smokkieromv4-s8-stuffs-for-s6-edge-g928f-10-04-17.3509275/) states that the kernel was compiled from Samsung G928F sources.
- **Tkkg1994, nonags and CrsMthw**, whom Smokkiekinz thanked in that thread for help with the kernel.
- **osm0sis** for [AnyKernel3](https://github.com/osm0sis/AnyKernel3), **topjohnwu** and the Magisk contributors for Magisk and magiskboot.
- **corsicanu and the hKtweaks contributors** for [hKtweaks](https://github.com/corsicanu/hKtweaks).
- **Nightshot (TechNoobForSale)** for initiating, directing and testing Insomniac Kernel Zero.

This is an independent project, developed with the assistance of ChatGPT (OpenAI) for version 1 and Claude (Anthropic) for versions 2 and 3.
