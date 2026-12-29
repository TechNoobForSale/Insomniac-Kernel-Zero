#!/bin/bash
# Puts a baked Image into the AnyKernel3 zip of the lab kernel (device tree, tools and installer stay).
# --autostart MHZ adds the start script that allows the new speed 30 seconds after the boot, for a --capped Image.
# Without it a --capped Image stays at 1552 MHz until somebody raises the limit by hand. The installer also
# removes the start script of an Inferno that was flashed before.
# --no-ssrm (after --autostart) lets the same script take the GPU and CPU limits away from Samsung's heat service (ssrm.rc).
# --off-file (after those) gives the start script an off switch: while /data/local/tmp/zero_stock exists, it waits and all clocks stay
# Samsung's. `adb shell touch` can make that file without root, in the 30 seconds after a boot or at any time before.
# --block ADDRESS keeps the kernel off the 4 KB page of a bad RAM cell (block_page.py): for one phone, never a release.
# --dt FILE takes this device tree instead of the zip's own (kernel/gpu and kernel/heat change it).
# usage: pack.sh [--dt FILE] [--autostart MHZ [--no-ssrm] [--off-file]] [--block ADDRESS] Inferno-MIFLAB-G928F-GPU772.zip Image "kernel name" out.zip
set -euo pipefail
HERE=$(dirname "$(readlink -f "$0")")
DT=; if [ "$1" = --dt ]; then DT=$(readlink -f "$2"); shift 2; fi
AUTO=; MHZ=; if [ "$1" = --autostart ]; then AUTO=init.inferno.rc; MHZ=$2; shift 2; [ "$MHZ" -gt 1552 ]; fi
SSRM=; if [ "$1" = --no-ssrm ]; then [ "$AUTO" ]; SSRM=ssrm.rc; shift; fi
OFF=; if [ "$1" = --off-file ]; then [ "$AUTO" ]; OFF=1; shift; fi
BLOCK=; if [ "$1" = --block ]; then BLOCK=$2; shift 2; fi
ZIP=$(readlink -f "$1"); IMG=$(readlink -f "$2"); NAME=$3; OUT=$(readlink -m "$4")
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
unzip -q "$ZIP" -d "$T"
cp "$IMG" "$T/Image"; chmod 644 "$T/Image"
if [ "$DT" ]; then [ "$(stat -c %s "$DT")" = "$(stat -c %s "$T/dt")" ]; cp "$DT" "$T/dt"; chmod 644 "$T/dt"; fi
case "$NAME" in *[\'\|\&\\]*) echo "no quotes or | & \\ in the name"; exit 1;; esac
[ "$(grep -c '^kernel.string=' "$T/anykernel.sh")" = 1 ]
sed -i "s|^kernel.string=.*|kernel.string=$NAME|" "$T/anykernel.sh"
rm -f "$T/init.inferno.rc"
if [ "$AUTO" ]; then
  # the kernel must know this speed
  python3 -c 'import sys; sys.exit(int(sys.argv[2]).to_bytes(4, "little") not in open(sys.argv[1], "rb").read())' "$T/Image" "${MHZ}000"
  sed "s/@MHZ@/$MHZ/g" "$HERE/$AUTO" > "$T/$AUTO"; if [ "$SSRM" ]; then cat "$HERE/$SSRM" >> "$T/$AUTO"; fi
  if [ "$OFF" ]; then
    [ "$(grep -c '"sleep 30"$' "$T/$AUTO")" = 1 ]
    sed -i -e 's|"sleep 30"$|"sleep 30; while [ -e /data/local/tmp/zero_stock ]; do sleep 5; done"|' \
           -e 's|^# so that no start of the phone.*|&\n# The crossbar between CPU, GPU and RAM gets faster together with the RAM. While /data/local/tmp/zero_stock exists, none of this happens.|' "$T/$AUTO"
  fi
  chmod 644 "$T/$AUTO"
fi
# goes in while the installer is still in the unpacked boot image, just before it leaves
[ "$(grep -c '^cd \$home;$' "$T/anykernel.sh")" = 1 ]
if grep -q '^# Inferno:' "$T/anykernel.sh"; then echo "the zip has an Inferno start script already, use the MIFLAB or a TEST zip"; exit 1; fi
sed "s/@MHZ@/$MHZ/g" "$HERE/ramdisk.sh" > "$T/ramdisk.part"
sed -i -e "/^cd \$home;\$/{
  r $T/ramdisk.part
  N
}" "$T/anykernel.sh"
rm "$T/ramdisk.part"
if [ "$BLOCK" ]; then
  python3 "$HERE/block_page.py" "$T/dt" "$T/dt.new" "$BLOCK"; mv "$T/dt.new" "$T/dt"; chmod 644 "$T/dt"
fi
sh -n "$T/anykernel.sh"
find "$T" -exec touch -h -d '2026-12-26 21:00:00 UTC' {} +
rm -f "$OUT"; cd "$T"
zip -r6 -X -q "$OUT" META-INF tools anykernel.sh init.zero.rc $AUTO Image dt LICENSE ramdisk patch modules
sha256sum "$OUT"
