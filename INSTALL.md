# Installation and recovery

These images target the original SM-G928F, ZEN LTE EUR revision 009 device using SmokkieROM V4 and Android 7.0. **Prerequisite: install SmokkieROM V4 on the SM-G928F and confirm it boots before flashing Zero.** Other ROMs may boot, but compatibility is untested and flashing this image alone may cause a bootloop. A verified TWRP Boot backup is mandatory. The boot image contains the originating SmokkieROM ramdisk and Magisk 13.3. Never flash it to a real Galaxy S8, another phone or an unknown partition.

The initial images each occupy 29,360,128 bytes. On the originating device TWRP 3.1.1-0 identified Boot as /dev/block/sda5, size 28 MiB. Verify the partition selection on your own device. Do not rely on that path on other devices.

Before installation save an independently verified TWRP backup of the existing Boot partition and a separate backup of important data. Leave hKtweaks and other startup tuning profiles disabled. Understand how to restore Boot with recovery. Flashing Boot cannot restore corrupted user data.

Use TWRP Install, Install Image, select the image and choose **Boot**. Do not wipe partitions. Reboot System. If the device bootloops, loses critical functionality or exhibits unexpected behavior, return to TWRP and restore the original Boot backup. The 772 MHz version provides the lower default GPU limit and is the recommended first test. The 852 MHz version requests a higher maximum during Android startup. Neither image pins the GPU clock.

SHA-256 values for the original generated images:

```text
958e9060584b583f468a1db85a363489af9b4ed73df502e8a54570e5833ed26c  Insomniac-Kernel-Zero-G928F-GPU772.img
392035cfb0c12a2e4d560d851385b2427f83e39507817320f14fb88bcd602fcd  Insomniac-Kernel-Zero-G928F-GPU852.img
```

On Windows PowerShell, use `Get-FileHash .\Insomniac-Kernel-Zero-G928F-GPU772.img -Algorithm SHA256`. Check again after transfer. If no image file is published in this repository, these hashes identify the privately built images and are not download links.

After boot, verify `uname -r`, root access, the thermal trip points, GPU maximum and voltage tables before applying adjustments. The supplied `check-zero.sh` is a read-only diagnostic run from a root Android shell with `sh check-zero.sh 772` or `sh check-zero.sh 852`. Review the output and all startup profiles before testing any overclock or voltage change.
