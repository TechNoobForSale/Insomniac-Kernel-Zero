# Timing of the GPU's own memories

`gpu_timing.c` is a small kernel module for GPU772 and Insomniac Kernel Zero 2. It changes the kernel's copy of the four fuses that hold the timing of
the GPU's memories (SYSREG + 0x1224, bits 5:4). Samsung's GPU driver then writes the new value by itself with the next speed change, before a higher speed
and after a lower one. The fuses stay as they are: `rmmod` or a restart brings everything back. What is known about the setting: [docs/gpu-and-heat.md](../../../docs/gpu-and-heat.md).

    insmod gpu_timing.ko; cat /proc/gpu_timing      # changes nothing yet
    echo 2 > /proc/gpu_timing                       # speeds with 900 mV or more: 872, 904, 940 MHz
    echo 1 800 > /proc/gpu_timing                   # from 800 mV up, so also 852 MHz and below
    echo 0 > /proc/gpu_timing                       # back to the fuses

Wrong values can give wrong pixels, a hanging GPU or a restart. Test with `gpulab try MHZ mV 30` first: its reference pictures are drawn at 772 MHz, which keeps the
fused timing as long as only the 900 mV range is changed. A heavy 3D benchmark has the last word.

It is built against Samsung's Exynos 7420 source (`make M=... modules`, vermagic `3.10.61SmokkieKERNEL_v2 SMP preempt mod_unload aarch64`). `test_timing.py Image kallsyms.txt gpu_timing.ko` runs it with the kernel's own `cal_set_ema()` in an emulator.
