# Reproduction verification

Verification performed on 2026-12-18, using the published patch code at commit [`d4c4164`](https://github.com/TechNoobForSale/Insomniac-Kernel-Zero/commit/d4c41648348ffab87fc2775443c889c6847a88ed), the original private Boot backup and Linux x86-64, Python 3.12.16 and libLLVM-17.

## Results

| Image | Size | SHA-256 | Result |
|---|---:|---|---|
| GPU772 | 29,360,128 bytes | `958e9060584b583f468a1db85a363489af9b4ed73df502e8a54570e5833ed26c` | Reproduced; byte-for-byte identical to saved original output |
| GPU852 | 29,360,128 bytes | `392035cfb0c12a2e4d560d851385b2427f83e39507817320f14fb88bcd602fcd` | Reproduced; SHA-256 matches original recorded digest |

The input backup matched the expected SHA-256 in BUILDING.md. Both variants passed the published `test.py` host test suite, produced manifests identical to `layout-772.json` and `layout-852.json`, and produced test logs identical to `results-772.txt` and `results-852.txt`. Both images passed `sha256sum -c SHA256SUMS`.

The tests verify image identity and patch boundaries, header and ramdisk preservation, clock table lookups and simulated PLL programming, voltage limits and mocked sysfs handlers, thermal table edits and mocked cooling/hotplug logic. They do not execute the real Android kernel or establish real-world electrical behavior, thermal safety or general device compatibility.

## Hardware evidence

The original maintainer's device booted and the observed measurements are documented in the [README](README.md#observed-testing). No additional physical device was put through testing during this reproduction. CPU/MIF voltage electrical response, actual cooling at the revised trips, and long-duration stability remain unverified. Do not deliberately heat a phone to extreme temperatures to test protection.

See [BUILDING.md](BUILDING.md) to reproduce locally with the exact input. The GPU772 image is available in the [v1.0.0 release](https://github.com/TechNoobForSale/Insomniac-Kernel-Zero/releases/tag/galaxys6edge%2B); GPU852 is not published. See [PROVENANCE.md](PROVENANCE.md).
