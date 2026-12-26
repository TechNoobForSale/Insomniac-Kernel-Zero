#!/usr/bin/env python3
"""Enable unsigned-module loading on the GPU772 kernel (lab use).

Changes ONE AArch64 instruction in the kernel Image so load_module takes the
success path regardless of the Samsung TIMA/lkmauth TrustZone result.

At kernel offset 0x76a38 (inside load_module), the stock kernel has
    cbz w21, +0x28      ; 34000155 -> branch to success only if lkmauth == 0
w21 holds the inlined lkmauth() return (0 = RET_LKMAUTH_SUCCESS). We replace it
with an unconditional
    b   +0x28           ; 1400000a -> always take the success path

Input is the raw kernel Image (sha256 39522f98...56df), not the boot image.
usage: patch_lkmauth.py Image.stock Image.patched
"""
import struct, sys, hashlib

STOCK_KERNEL = "39522f98cd6716174ee1d30a898b82515e8f8298ef7a9c6b539c8a785fc756df"
OFF = 0x76a38
OLD = 0x34000155   # cbz w21, .+0x28
NEW = 0x1400000a   # b   .+0x28

def main(src, dst):
    d = bytearray(open(src, "rb").read())
    if hashlib.sha256(d).hexdigest() != STOCK_KERNEL:
        sys.exit("input is not the stock GPU772 kernel Image")
    if struct.unpack_from("<I", d, OFF)[0] != OLD:
        sys.exit("instruction at 0x%x is not the expected cbz" % OFF)
    struct.pack_into("<I", d, OFF, NEW)
    with open(dst, "xb") as f:
        f.write(d)
    print(hashlib.sha256(bytes(d)).hexdigest(), dst)

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
