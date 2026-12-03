# Xbox 360 Recomp Disc Tools

Gets a game's files out of its discs and packages, in the shape a static recompilation port needs: one game folder
(multi-disc games merged), title updates unpacked, and the decrypted, patched `default.xex` image that
[XenonRecomp](https://github.com/hedge-dev/XenonRecomp) and the port's loader read.

One command-line tool, Python 3.8+ with only the standard library, plus a small native `xex_dump` for the step
that needs XenonRecomp's XEX code. MIT licensed. It contains no game data and no console keys.

> Only download from the official [Forge](https://git.8gramlabs.com/8gramlabs/Xbox360-Recomp-DiscTools),
> [GitLab](https://gitlab.com/octagram-labs-group/Xbox360-Recomp-DiscTools) or
> [GitHub](https://github.com/760hdz-creator/Xbox360-Recomp-DiscTools) repositories (releases pages once there
> are releases), or from recomp launcher sites like [RecompLauncher](https://recomplauncher.com) or
> [Quiver](https://github.com/tgeorgiadis/quiver).

## Commands

| Command | Does |
|-|-|
| `disc.py iso list IMAGE [--all]` | the file system of a disc image: XGD1 (original Xbox), XGD2, XGD3 or a trimmed xiso |
| `disc.py iso extract IMAGE OUT [--file P ...]` | every file, or the ones named |
| `disc.py xex info FILE` | title ID, media ID, version, disc number, entry point, sections, imports, static library versions (the XDK build), and for a `.xexp` which version it patches from and to; `--file default.xex` reads it straight from a disc image |
| `disc.py stfs info PACKAGE` | an STFS package (LIVE, PIRS, CON: title update, DLC, save): content type, title, display name, files |
| `disc.py stfs extract PACKAGE OUT [--content-header]` | its files; `--content-header` also writes the `XCONTENT_DATA` a runtime's content enumerator returns for it |
| `disc.py merge DISC1 DISC2 ... --out DIR [--layout NAME] [--dry-run]` | one folder from several discs (images or folders), with a report of what each disc adds |
| `native/xex_dump.exe IN.xex [--patch TU.xexp] --out-img default.img` | decrypt, decompress, apply a title update, write the flat image; prints XenonRecomp's TOML helper addresses |

Every path that comes from a disc or package is checked before anything is written: no `..`, separators, drive
letters or control characters, and no file can land outside the output folder.

## From discs to a recompilable image

```
py -I disc.py merge disc1.iso disc2.iso --out game --layout _dvd.layout
py -I disc.py stfs extract "TU package" tu
py -I disc.py xex info tu/default.xexp                  # patch: version 0.0.0.5 -> 0.0.3.5
native\xex_dump.exe game/default.xex --patch tu/default.xexp --expect-from 0.0.0.5 --expect-to 0.0.3.5 ^
    --out-img game/default.img --out-header game/default.xexhdr
```

`xex_dump` prints the image base, size, entry point and the `*_address` lines XenonRecomp's config needs.
`--out-header` saves the XEX header for runtimes that map it (`RtlImageXexHeaderField`).

### Merging discs

Paths are matched without case, as on the console. A path on several discs with the same contents is copied once.
Different contents is a **conflict**: disc 1's copy goes into the output, the others into
`disc_merge_conflicts/discN/` next to it, and the report lists it. Usually that is the executable (each disc's
`default.xex` knows its own disc number) and nothing the game needs from disc 2.

Some engines keep their own table of the files on each disc. Ubisoft's Unreal-based titles use `_dvd.layout`, and
with only disc 1's table the game cannot open any disc 2 file. `--layout _dvd.layout` merges that table instead of
treating it as a conflict.

### Building xex_dump

```
native\build.bat <XenonRecomp checkout, built>
```

Needs Visual Studio 2022 Build Tools and LLVM (clang-cl). It links XenonRecomp's XenonUtils, which does the XEX
decryption and patching; this repository adds only the command line around it.

## Checked on real discs

- Splinter Cell: Blacklist (XGD3, two discs), Conviction (XGD2), and two original Xbox xiso images list and read.
- Blacklist's four title update packages extract byte for byte the same as the C++ extractor the port used before.
- Blacklist's disc merge gives the same 1,811 files, the same 419 files added by disc 2 and the same conflicts as
  the port's own merge script.
- disc 1 `default.xex` + TU3 `.xexp` through `xex_dump` gives an image with the same SHA-256 as the one the
  Blacklist port runs.

## Limits

- STFS packages with two copies of each hash table (most saves) are read while they have at most 170 blocks
  (680 KB). Larger ones are refused instead of read wrong.
- `merge` reads every shared file on both discs to compare them, so it takes a few minutes on full discs.

## Tests

```
py -I -m unittest discover -s tests
```

The tests build small disc images and packages in memory; no game files needed.

## License

MIT, see [LICENSE](LICENSE). Grew out of 8gram Labs' own port scripts; see [AUDIT.md](AUDIT.md).
