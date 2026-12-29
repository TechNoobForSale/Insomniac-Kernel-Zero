# What was checked

## Version 2.0.0

`Insomniac-Kernel-Zero-2B-G928F.zip`, SHA-256 `643c4e8069e7f150935bfb44421493cc15f2729c8a457c10065f89e841466909`, 26 December 2026.

**On the phone** (one SM-G928F with SmokkieROM V4). The tests ran on beta 5, whose kernel differs from the release only in its name (16 bytes in two places). The release's start script also takes the limits away from Samsung's heat service, which beta 5 didn't. The release zip itself has not been flashed yet.

| | Result |
|---|---|
| Boot, start script | Works. RAM at 1552 MHz first, 1812 MHz after 30 seconds |
| Speeds and voltages read back | As planned: 1812 MHz at 900 mV, and all eleven GPU voltages |
| 3DMark Slingshot, GPU 852 MHz, RAM 1812 MHz | **Passed several times.** Samsung's heat service held the GPU at 544 MHz for part of the earlier runs. The last one ran without that: 282 s at 852 MHz, 11 s at 772, 0.3 s at 544, battery 31 °C |
| 3DMark Slingshot, GPU 872, 904 or 940 MHz | **Failed at every voltage tried**, see [all runs](zero2/docs/gpu-and-heat.md#results-on-the-phone) |
| 872 MHz, 925 mV, faster timing of the GPU's memories (module, not in the release) | 30 seconds clean, then 3DMark switched the phone off. Unknown whether the timing or the GPU is the limit |
| RAM at 1808 MHz (lab, 900 mV, tuned delays) | 328 GB without wrong data |
| RAM at 1792 MHz, version before this one | Passed 3DMark Slingshot Extreme, no crash in daily use |
| Limits of Samsung's heat service off | GPU: done by hand, no limit came back in a whole benchmark, and nothing about it in Android's log. The start script and the CPU limit: not tried yet |
| Heat guard | Seen reacting in a 5 second load. A long load has not been measured |
| DevInfo Overlay | Shows the GPU's load and speed |

One run at 872 MHz and 950 mV switched the phone off instead of freezing it. The cause was not found. A worn battery is the likeliest one, but the RAM, which ran at 1812 MHz, can't be ruled out.

**In an emulator, with the kernel's own code:** all changes between the 11 GPU speeds with clock and voltage, every voltage group of the chip, RAM switching with limits, heat and sleep, throttling with a simple heat model, a GPU clock that never locks. **The installer** was run on boot images in files: a rooted SmokkieROM, a simulated ROM without root, a second flash, an older start script, and phones it has to refuse.

**Not checked:** other phones, other ROMs, long sleep, battery life, weeks of use at 1812 MHz.

The zip can be rebuilt byte for byte from the v1.0.0 release, see [BUILDING.md](BUILDING.md).

## Version 1.0.0

Verification performed on 2026-12-18, using the published patch code at commit [`d4c4164`](https://github.com/TechNoobForSale/Insomniac-Kernel-Zero/commit/d4c41648348ffab87fc2775443c889c6847a88ed), the original private Boot backup and Linux x86-64, Python 3.12.16 and libLLVM-17.

### Results

| Image | Size | SHA-256 | Result |
|---|---:|---|---|
| GPU772 | 29,360,128 bytes | `958e9060584b583f468a1db85a363489af9b4ed73df502e8a54570e5833ed26c` | Reproduced; byte-for-byte identical to saved original output |
| GPU852 | 29,360,128 bytes | `392035cfb0c12a2e4d560d851385b2427f83e39507817320f14fb88bcd602fcd` | Reproduced; SHA-256 matches original recorded digest |

The input backup matched the expected SHA-256 in BUILDING.md. Both variants passed the published `test.py` host test suite, produced manifests identical to `layout-772.json` and `layout-852.json`, and produced test logs identical to `results-772.txt` and `results-852.txt`. Both images passed `sha256sum -c SHA256SUMS`.

The tests verify image identity and patch boundaries, header and ramdisk preservation, clock table lookups and simulated PLL programming, voltage limits and mocked sysfs handlers, thermal table edits and mocked cooling/hotplug logic. They do not execute the real Android kernel or establish real-world electrical behavior, thermal safety or general device compatibility.

### On the phone

The original maintainer's device booted and the observed measurements were these: hKtweaks exposed the CPU, GPU and MIF voltages. At 544 MHz, lowering the GPU voltage from 750 to 725 mV lowered the regulator reports from 737.5 to 712.5 mV. The GPU driver reported 852 MHz under load with a 925 mV input. The 95 to 99 °C trips were read back, and a run capped at 2000/1296 MHz reached a sampled 92 °C without a CPU cooling state. No additional physical device was put through testing during this reproduction. CPU/MIF voltage electrical response, actual cooling at the revised trips, and long-duration stability remain unverified. Do not deliberately heat a phone to extreme temperatures to test protection.

See [BUILDING.md](BUILDING.md) to reproduce locally with the exact input. The GPU772 image is available in the [v1.0.0 release](https://github.com/TechNoobForSale/Insomniac-Kernel-Zero/releases/tag/galaxys6edge%2B); GPU852 is not published. See [PROVENANCE.md](PROVENANCE.md).
