# GPU test tool

`timing/` is a module that changes the timing of the GPU's own memories.

`gpulab.c` runs on a phone with a kernel that has GPU steps above 852 MHz (`kernel/gpu`). As root:

- `gpulab`: kernel name, speeds, voltages and temperature now. Changes nothing.
- `gpulab map MHZ [FROM [TO]]`: counts the wrong pictures at each voltage under a steady load, with pauses and with speed
  changes. 852 MHz's voltage to 1000 mV if none is given. Shows whether more voltage helps or hurts.
- `gpulab find`: a clean voltage for each speed above 852 MHz, slowest first, at most 1000 mV. Stops at the first speed that
  has none. About 5 minutes per speed. It starts 25 to 75 mV
  above 852 MHz's voltage, looks for the lowest clean one and then checks that the next ones up are clean too.
- `gpulab find 1052 1050`: the same for one speed, up to the given voltage. The kernel takes at most 1100 mV.
- `gpulab try MHZ [mV] [SECONDS]`: one speed at one voltage.
- `gpulab long MHZ [mV] [MINUTES]`: with speed changes, sudden pauses and the RAM at full speed.

A speed counts as real when arithmetic that never leaves the GPU's registers gets faster by exactly as much
as the clock. Errors are found by drawing the same six pictures as at 772 MHz (shading, textures, blending,
depth, 37,000 small triangles each) and comparing every bit on the GPU. While `find` and `try` run, the RAM stays at
1552 MHz, so that an error can only come from the GPU.

Below 80 C it just works, above that it rests. All settings go back at the end. Each step is in
`/data/local/tmp/gpulab.txt` and `gpulab.state` before it starts: after a freeze, the same command goes on
where it stopped and counts that step as failed.

A clean run is not a promise. A heavy 3D benchmark, several times, has the last word.

    $NDK/aarch64-linux-android24-clang -mcpu=cortex-a57 -O2 -s -o gpulab gpulab.c -lEGL -lGLESv3
    # on a PC, with Mesa's software GPU and a pretend phone:
    mkdir -p /tmp/gpulab-test/devices/14ac0000.mali
    gcc -O2 -DSECS=1 -o test_gpulab test_gpulab.c -lEGL -lGLESv2 -lpthread && EGL_PLATFORM=surfaceless ./test_gpulab find
