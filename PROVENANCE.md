# Source provenance and release readiness

Insomniac Kernel Zero modifies SmokkieKERNEL v2 for the Galaxy S6 edge+ SM-G928F (Exynos 7420, ZEN LTE EUR revision 009) running Samsung Experience on Android 7.0 Nougat, as tested on SmokkieROM V4. It is an independent effort by Nightshot (TechNoobForSale), with AI assistance, and not an official update from the original kernel author.

## Background

The original kernel advertised an 800 MHz GPU operating point that lacked a matching PLL rate and ASV voltage row. The inspection identified a valid 852 MHz ASV entry; Insomniac replaces the unsupported 800 MHz entry with a coordinated 852 MHz operating point and matching clock programming. The project also adds runtime-selectable CPU frequency limits, per-frequency voltage controls for both CPU clusters, GPU and MIF, GPU limit readback, and revised thermal trip policy. Version 2 adds a 1812 MHz RAM step, GPU steps at 872, 904 and 940 MHz and gradual throttling. These changes are binary patches, not edits to a recovered C source tree.

## Source recovery effort

Nightshot has made a best-effort attempt to locate the original source, including the original author's incomplete GitHub repository and Samsung-derived Exynos 7420 Nougat sources. The development lineage is Samsung's kernel, modified by Smokkiekinz and collaborators, then further modified by Nightshot through the published binary patches. The extent of the original modifications cannot be quantified from the incomplete tree. These references are provided transparently, not as a claim that the complete corresponding source has been recovered.

## Upstream references

| Source | Pinned revision | Relevance |
|---|---|---|
| [SmokkieROM V4 XDA thread](https://xdaforums.com/t/rom-kernel-smokkieromv4-s8-stuffs-for-s6-edge-g928f-10-04-17.3509275/) | April 2017 release | Original project and credits |
| [smokkiekinz/Smokkie-kernel](https://github.com/smokkiekinz/Smokkie-kernel/tree/8b7026077c6a2c328c88784649552feb4b9ef951) | `8b7026077c6a2c328c88784649552feb4b9ef951` | Original author's partial repository; the root contains only README.md, android, block and security. It lacks the full kernel build system and tree. |
| [fakemanoan/Samsung_Kernel_Sources](https://github.com/fakemanoan/Samsung_Kernel_Sources/tree/7f951eb62e6f80d131e4a94b604423d6c055a271) | `7f951eb62e6f80d131e4a94b604423d6c055a271` (N920W8VLU4CQC9) | Samsung-derived Nougat 3.10.61 reference with ZEN LTE EUR support; not verified as the exact SmokkieKERNEL v2 source. |

Smokkiekinz is credited for the original ROM and kernel; Tkkg1994, nonags and CrsMthw are credited for the assistance acknowledged in the original thread. See the [README](README.md#credits) for the other contributors.

## Public binary release status

**Versions 2 and 3** are an AnyKernel zip with the patched kernel and device tree. They are built from the published version 1 files and the patches in [zero2/](zero2/), and contain no ramdisk, no Magisk app and nothing else from SmokkieROM. Its installer is [AnyKernel3](https://github.com/osm0sis/AnyKernel3) with magiskboot, busybox and magiskpolicy.

**Version 1** (GPU772) is a Boot image that is reproducible from the exact original backup, see [VALIDATION.md](VALIDATION.md). It contains the original boot header, ramdisk (including Magisk 13.3) and other original material. GPU852 has not been published. Distribution rights for the embedded components of that image remain unresolved.

For all of them, the complete corresponding source of the SmokkieKERNEL v2 binary remains unavailable. Neither source reference listed above is represented as that source.

The kernel's GPLv2 license permits modification and redistribution subject to its terms, including the applicable source-distribution obligations in [section 3](https://www.gnu.org/licenses/old-licenses/gpl-2.0.html). The original author's credits and the binary patch scripts alone do not establish compliance. No blanket license is asserted for every component of the original Boot backup.

If you have the full SmokkieKERNEL v2 source, its build configuration and corresponding toolchain/build instructions, please open an issue providing a verifiable reference. Do not upload private device backups or personal data.
