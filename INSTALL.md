# Installation and recovery

For the **SM-G928F** only, on a **Samsung-based Android 7 ROM** that already boots. The installer refuses other models and Android versions. It was used on a phone with SmokkieROM V4; other ROMs are untested. Never flash it on a real Galaxy S8 because an S8 port shows that name.

## Version 2 (zip)

1. **Back up Boot, EFS and Data in TWRP** and copy them to a PC. A kernel can be undone by restoring Boot, corrupted data can't.
2. Turn off every tuning profile that an app applies at boot, above all voltages.
3. Compare the checksum of the zip with `SHA256SUMS` from the release. On Windows PowerShell: `Get-FileHash .\Insomniac-Kernel-Zero-2B-G928F.zip -Algorithm SHA256`.
4. In TWRP choose **Install**, select the zip and flash it. Don't wipe anything. Reboot.

The zip replaces the kernel and its device tree and leaves the ROM's ramdisk and Magisk alone, except for a small start script for the RAM and [Samsung's heat service](THERMALS.md#samsungs-heat-service-ssrm). ROMs without SmokkieROM's deep sleep fix get that too, and unrooted ROMs lose dm-verity, because they wouldn't boot otherwise. It doesn't root the phone.

### Check it

Wait a minute after Android has started, then from a PC:

```sh
adb shell "su -c 'uname -r; cat /sys/class/devfreq/exynos7-devfreq-mif/cur_freq'"
```

It must show `3.10.61-Insomniac Kernel Zero 2`, and `1812000` when the RAM runs at full speed. A lower number is normal when the phone is idle. `check-zero.sh` in this repository looks at everything else, including the RAM controller's voltage (`900000` µV at 1812 MHz), without changing anything:

```sh
adb push check-zero.sh /data/local/tmp/
adb shell "su -c 'sh /data/local/tmp/check-zero.sh 2'"
```

### Test your phone

RAM that is too fast can damage data without a crash, so test first and put important data on the phone later. Use airplane mode.

1. Run a heavy 3D benchmark three times in a row, for example 3DMark Slingshot Unlimited. Plain memory tests are not enough: 1856 and 1872 MHz were clean in all of them and still crashed in 3DMark.
2. If the phone freezes, restarts or switches off, the RAM is too fast for it. This takes the overclock back until the next boot:
   ```sh
   adb shell "su -c 'echo 1552000 > /sys/class/devfreq/exynos7-devfreq-mif/max_freq'"
   ```
   To get rid of it for good, go back to version 1 or restore Boot. If you can't get into Android, you have 30 seconds after each start before the RAM speeds up, or use TWRP.
3. Only then raise the GPU: 852 MHz first. For 872, 904 and 940 MHz see the [README](README.md#872-904-and-940-mhz). One step at a time, with 3DMark after each. More voltage is not always better, it also means more heat and current.

### Go back

Restore Boot in TWRP. That also removes the start script. Flashing version 1's zip over version 2 works too: the start script stays in the ramdisk then. It can't speed up the RAM, because that kernel has no 1812 MHz, but it still switches off the limits of Samsung's heat service.

## Version 1 (image)

`Insomniac-Kernel-Zero-G928F-GPU772.img` is a raw Boot image with SmokkieROM's ramdisk and Magisk 13.3. It needs SmokkieROM V4 to be installed and booting. In TWRP use Install, **Install Image** and choose **Boot**. The image is 29,360,128 bytes, and Boot was `/dev/block/sda5` on my phone. Don't rely on that path elsewhere.

```text
958e9060584b583f468a1db85a363489af9b4ed73df502e8a54570e5833ed26c  Insomniac-Kernel-Zero-G928F-GPU772.img
392035cfb0c12a2e4d560d851385b2427f83e39507817320f14fb88bcd602fcd  Insomniac-Kernel-Zero-G928F-GPU852.img
384b12222c8629137c9381550aa1fbaacec8b4ac7093be41ea3db4d02175d484  Insomniac-Kernel-Zero-G928F-Nougat.zip
```

GPU852 was never published. After the boot, `sh check-zero.sh 772` or `sh check-zero.sh 852` from a root shell checks it.
