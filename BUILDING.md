# Patch reproduction

The exact original SmokkieKERNEL source is not available here. These tools apply the project's modifications directly to one specific compiled binary and its device tree. They do not reconstruct the original C source and do not demonstrate GPL compliance for redistributing the resulting kernel binary.

Required input is the originating TWRP Boot backup, 29,360,128 bytes, SHA-256 `918dbd1f33737688f5b4da209f39be7d1bb50901881fd289a03f5d609ac78574`. The scripts reject other inputs. Linux x86-64, Python 3 and libLLVM-17 are required. Run Python normally, not with optimization (`-O` or `-OO`), because the scripts use assertions for validation. The assembly and patch scripts generate image-specific AArch64 code and preserve the original ramdisk and header. The original backup is not included. See [PROVENANCE.md](PROVENANCE.md) for upstream references.

From this directory, for each variant run:

```sh
python3 build.py /path/to/boot.emmc.win 772
python3 zero.py
python3 test.py /path/to/boot.emmc.win
cmp layout.json layout-772.json
```

Replace `772` with `852` and compare against `layout-852.json` for the other variant. The first command generates an intermediate image. The second generates the final Insomniac image. `SHA256SUMS` records the generated final images. `test.py` executes a limited AArch64 interpreter with mocked services. Those host tests are not a substitute for real hardware validation. After both variants have been produced, run `sha256sum -c SHA256SUMS`; see [VALIDATION.md](VALIDATION.md) for the verified outputs.

`hKtweaks-2.1.0-ZEN.patch` is an optional application-source patch and requires the original hKtweaks v2.1.0 source. The existing app can expose compatible interfaces but has narrower voltage slider limits. The patch has not been built into an APK in this project.
