# Building it yourself

The exact original SmokkieKERNEL source is not available. These tools change specific places in a compiled kernel and its device tree. They do not reconstruct the original C source and do not demonstrate GPL compliance for redistributing the resulting kernel binary.

## Versions 2 and 3

You need Linux, Python 3, the Android NDK (r26d was used) and `Insomniac-Kernel-Zero-G928F-Nougat.zip` from the [v1.0.0 release](https://github.com/TechNoobForSale/Insomniac-Kernel-Zero/releases/tag/galaxys6edge%2B), SHA-256 `384b12222c8629137c9381550aa1fbaacec8b4ac7093be41ea3db4d02175d484`. The kernel, the device tree and the installer come from that zip.

The kernel's list of symbols comes from a phone that runs version 1:

```sh
adb shell "su -c 'echo 0 > /proc/sys/kernel/kptr_restrict; cat /proc/kallsyms'" > kallsyms.txt
```

Then, from this directory:

```sh
LLVM=$NDK/toolchains/llvm/prebuilt/linux-x86_64/bin
ZIP=Insomniac-Kernel-Zero-G928F-Nougat.zip
unzip $ZIP Image dt

python3 zero2/lab/patch_lkmauth.py Image Image.lab      # leave this out to keep Samsung's module check, and use Image below
python3 zero2/kernel/mif/bake.py --fast 1812 --capped Image.lab Image.ram kallsyms.txt $LLVM
python3 zero2/kernel/gpu/bake_gpu.py --name "3.10.61-Insomniac Kernel Zero 2" Image.ram Image.gpu kallsyms.txt $LLVM
python3 zero2/kernel/heat/bake_heat.py Image.gpu Image.full kallsyms.txt $LLVM
python3 zero2/kernel/gpu/bake_gpu.py --dt dt dt.gpu
python3 zero2/kernel/heat/bake_heat.py --dt dt.gpu dt.full

# version 2 ends here:
zero2/kernel/mif/pack.sh --dt dt.full --autostart 1812 --no-ssrm $ZIP Image.full \
  "Insomniac Kernel Zero 2 for SM-G928F by TechNoob (based on SmokkieKERNEL v2)" Insomniac-Kernel-Zero-2B-G928F.zip

# version 3 is the same kernel with the faster crossbar:
python3 zero2/kernel/mif/bake_crossbar.py --mhz 632 --name "3.10.61-Insomniac Kernel Zero 3" Image.full Image.zero3 kallsyms.txt $LLVM
zero2/kernel/mif/pack.sh --dt dt.full --autostart 1812 --no-ssrm --off-file $ZIP Image.zero3 \
  "Insomniac Kernel Zero 3 for SM-G928F by TechNoob (based on SmokkieKERNEL v2)" Insomniac-Kernel-Zero-3-G928F.zip
```

| File | SHA-256 |
|---|---|
| `Image` | `39522f98cd6716174ee1d30a898b82515e8f8298ef7a9c6b539c8a785fc756df` |
| `dt` | `177295b0bb41fa1795b40cac1469d817f1713b558aaaaa7ac22db19ecb25837b` |
| `Image.lab` | `01e3fc501ffd6b206420e99c05df800475aef8bc90e264339fb23adace906f10` |
| `Image.ram` | `dc9cf537a71433b448c090384eac4826f264d3b5340d00ac0b91d80c8e3744db` |
| `Image.gpu` | `086be515df7396f09309371ba31c95d0fe8bc022eaa13ae5b321e26e614bbc44` |
| `Image.full` | `0d8e244f529ef2b8b44c8dc6277b0b565ed2a2a99b19bcedd2712ab3aa337f86` |
| `dt.full` | `8fc0bcf6c1204d678e814a725e2a27b07c309bdb8fcfc129b976556a0ebcba5a` |
| `Insomniac-Kernel-Zero-2B-G928F.zip` | `643c4e8069e7f150935bfb44421493cc15f2729c8a457c10065f89e841466909` |
| `Image.zero3` | `a957cc9a3cd9356264ceeb3cc30c8136f7640d920095539719b3f865fc243dc9` |
| `Insomniac-Kernel-Zero-3-G928F.zip` | `09101aa41e5f61acf1a0adb78f85176a5d0ff8fa093ccadee37a3735abdefa38` |

`--fast` takes other RAM speeds from 1744 to 1904 MHz in steps of 4, `--mhz` with `--add` other GPU steps, and `--mhz` of `bake_crossbar.py` crossbar speeds from 600 to 656 MHz in steps of 8. Without `--no-ssrm`, [Samsung's heat service](THERMALS.md#samsungs-heat-service-ssrm) keeps its limits. Give every build its own name, or hKtweaks shows voltages that it saved for another list of speeds.

The checks need `pip install unicorn pyelftools`, and `qemu-arm-static` for the installer:

```sh
python3 zero2/kernel/mif/emu_crossbar.py Image.full Image.zero3 kallsyms.txt 200 1 632        # steps, seed, MHz
python3 zero2/kernel/gpu/emu_gpu.py Image.zero3 dt.full kallsyms.txt
python3 zero2/kernel/heat/emu_heat.py Image.zero3 dt.full kallsyms.txt
python3 zero2/kernel/test_zip.py Insomniac-Kernel-Zero-3-G928F.zip Insomniac-Kernel-Zero-G928F-GPU772.img
```

`emu_bake.py`, the check of the RAM code, also needs the lab module of the RAM research, which is not in this repository.

The test modules in `zero2/lab` build against Samsung's kernel source with Google's GCC 4.9 for Android:

```sh
make -C $KERNEL_OUT ARCH=arm64 CROSS_COMPILE=aarch64-linux-android- M=$PWD/zero2/lab/bus modules
```

## Version 1

Required input is the originating TWRP Boot backup, 29,360,128 bytes, SHA-256 `918dbd1f33737688f5b4da209f39be7d1bb50901881fd289a03f5d609ac78574`. The scripts reject other inputs. Linux x86-64, Python 3 and libLLVM-17 are required. Run Python normally, not with optimization (`-O` or `-OO`), because the scripts use assertions for validation. The assembly and patch scripts generate image-specific AArch64 code and preserve the original ramdisk and header. The original backup is not included. See [PROVENANCE.md](PROVENANCE.md) for upstream references.

From this directory, for each variant run:

```sh
python3 build.py /path/to/boot.emmc.win 772
python3 zero.py
python3 test.py /path/to/boot.emmc.win
cmp layout.json layout-772.json
```

Replace `772` with `852` and compare against `layout-852.json` for the other variant. The first command generates an intermediate image. The second generates the final Insomniac image. `SHA256SUMS` records the generated final images. `test.py` executes a limited AArch64 interpreter with mocked services. Those host tests are not a substitute for real hardware validation. After both variants have been produced, run `sha256sum --ignore-missing -c SHA256SUMS`; see [VALIDATION.md](VALIDATION.md) for the verified outputs.

`hKtweaks-2.1.0-ZEN.patch` is an optional application-source patch and requires the original hKtweaks v2.1.0 source. The existing app can expose compatible interfaces but has narrower voltage slider limits. The patch has not been built into an APK in this project.
