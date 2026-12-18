# Insomniac Kernel Zero

An experimental kernel modification for the Samsung Galaxy S6 edge+ **SM-G928F** (ZEN LTE EUR, Exynos 7420), intended for Samsung Experience on Android 7.0 Nougat, as tested with SmokkieROM V4. It was created for Nightshot's device from his TWRP Boot backup. Other revisions, firmware builds and Nougat ROMs have not been tested. The ROM can identify the phone as SM-G955F because of its S8 software port. This does not make the image compatible with an S8.

## Status and source availability

The exact source tree used to build SmokkieKERNEL v2 is currently unavailable. This repository contains the assembly, binary patch scripts, tests and manifests for the changes made by Insomniac Kernel Zero. **It does not contain the complete corresponding kernel source.** The patcher requires the precise original Smokkie Boot image identified in [BUILDING.md](BUILDING.md). The closest Samsung-derived reference source has not been proven to match the original binary. We welcome verifiable information about the exact source.

Credits alone do not necessarily satisfy licensing requirements. The Linux kernel is GPL-2.0-only with its documented syscall exception. GPL obligations and rights for each component, including the Magisk-modified ramdisk and bundled proprietary material, must be assessed separately. Providing patch scripts does not automatically provide the complete corresponding source. XDA publication has its own source requirements. No claim is made that this repository currently meets them.

See [PROVENANCE.md](PROVENANCE.md) for pinned upstream source references and the remaining public binary release requirements. Both variants have been reproduced from the original backup and passed the published host tests; see [VALIDATION.md](VALIDATION.md).

## Features

- BIG CPU entries through 2496 MHz and LITTLE entries through 2000 MHz, with initial limits of 2100 and 1500 MHz respectively. Higher limits require an explicit runtime gate and compatible policy settings.
- Per-frequency CPU BIG, CPU LITTLE, GPU and MIF voltage control using hKtweaks-compatible sysfs nodes. Requests accept offsets from -150 to +100 mV in 6.25 mV steps, subject to the individual regulator bounds. Defaults are zero offset.
- An 852 MHz Mali GPU entry replaces the nonfunctional 800 MHz entry. Two images were created with default maximums of 772 and 852 MHz. Initial GPU and wake frequencies remain lower, and actual frequency depends on governor, load, calibration and other limits.
- GPU maximum frequency readback and control for hKtweaks 2.1.0. Its original voltage-slider range is narrower than the kernel range. An optional application source patch is included, without a built APK.
- CPU thermal trips at 95, 96, 97, 98 and 99°C. The first caps BIG at 1704 MHz and LITTLE at 1500 MHz. Original upper trigger enable states and IPA settings are retained. The first GPU thermal stage is at 95°C. See [THERMALS.md](THERMALS.md).

These are experimental modifications to a 2017 kernel binary, not a conventional kernel source build. High overclocks and voltage changes can cause instability, data loss or hardware damage. Higher thermal trips reduce the time available for cooling. Keep tuning and overclock profiles from applying on boot, maintain a verified Boot backup and separate data backup, and stop use if the phone becomes uncomfortably hot or behaves unexpectedly. Temperature readings may change rapidly between samples.

## Boot images and installation

**Public release status:** the images have been generated and verified, but are not hosted as public GitHub downloads pending recovery of the corresponding kernel source and review of the boot image's bundled material. The published patching tools can reproduce them from the exact input backup.

The images are raw 28 MiB Android Boot partition images for TWRP **Install Image**, not flashable ZIPs. The original Boot backup contained Magisk 13.3 and the images retain its ramdisk. Preserving those bytes does not guarantee Magisk compatibility on another ROM or device. A copy of the exact source image was not derived from a clean Samsung firmware package.

**Installation prerequisite:** SmokkieROM V4 must already be installed and booting on the SM-G928F, with a verified TWRP Boot backup available. Other ROMs may work but are untested and may fail to boot.

See [INSTALL.md](INSTALL.md) for image selection, checksums, installation, backup and recovery. Confirm the image checksum before and after transfer. Start with the 772 MHz default. Never flash on an S8 or a different device simply because its model property matches the ported ROM.

## Observed testing

On the original user's G928F, the device booted with the renamed kernel. hKtweaks exposed CPU, GPU and MIF voltage controls. The 544 MHz GPU maximum was observed working. At 544 MHz, lowering the GPU table entry from 750000 to 725000 µV coincided with the closed-loop input dropping by 25000 µV and repeated regulator reports dropping from 737500 to 712500 µV. The GPU driver reported 852 MHz under load with a 925000 µV input and dynamic voltage readings. These are software-reported measurements, and clocks have not been verified independently at the PLL or exhaustively tested for stability.

The 95–99°C CPU trip temperatures were read back on the phone. A run capped at 2000/1296 MHz reported no CPU cooling state through a sampled 92°C and scored 644 in Insomniac. Cooling behavior at and above 95°C remains unverified. CPU and MIF voltage controls have appeared in the app, but their electrical behavior remains to be independently tested. A single device boot and short benchmark do not establish compatibility or long-term stability.

## Credits and provenance

- **Samsung** and the upstream Linux and Android kernel contributors for the Exynos 7420 kernel foundation.
- **Smokkiekinz** for SmokkieROM and SmokkieKERNEL. The [original XDA thread](https://xdaforums.com/t/rom-kernel-smokkieromv4-s8-stuffs-for-s6-edge-g928f-10-04-17.3509275/) states that the kernel was compiled from Samsung G928F sources.
- **Tkkg1994, nonags and CrsMthw**, whom Smokkiekinz thanked in that thread for help with the kernel. Their precise contributions to this binary have not been independently established.
- **corsicanu and hKtweaks contributors** for [hKtweaks](https://github.com/corsicanu/hKtweaks), used to expose and test compatible controls.
- **topjohnwu and Magisk contributors** for Magisk. The original image contained Magisk 13.3.
- **Nightshot (TechNoobForSale)** for initiating, directing and testing Insomniac Kernel Zero. The patch and its tests were developed with AI assistance.

This is an independent project. Attribution does not imply endorsement or that any credited developer reviewed this modification.
