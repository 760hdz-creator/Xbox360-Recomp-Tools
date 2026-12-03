# Xbox 360 Recomp Tools

Shared tools for statically recompiled Xbox 360 games ([XenonRecomp](https://github.com/hedge-dev/XenonRecomp)
ports), in one repository. They come out of three 8gram Labs ports: Splinter Cell: Double Agent, Conviction and
Blacklist. Every tool works without game files of its own and ships none. MIT licensed.

> Only download from the official [Forge](https://git.8gramlabs.com/8gramlabs/Xbox360-Recomp-Tools),
> [GitLab](https://gitlab.com/octagram-labs-group/Xbox360-Recomp-Tools) or
> [GitHub](https://github.com/760hdz-creator/Xbox360-Recomp-Tools) repositories (releases pages once there are
> releases), or from recomp launcher sites like [RecompLauncher](https://recomplauncher.com) or
> [Quiver](https://github.com/tgeorgiadis/quiver).

| Folder | Tool | What it does |
|-|-|-|
| [docs/pitfalls](docs/pitfalls/) | Pitfalls | Catalog of the bugs Xbox 360 recomp ports hit, with symptom, cause and fix |
| [runtime](runtime/) | Runtime | C++ kernel/XAM library a port links: memory, threads, fibers, files, content, input, XMA audio |
| [namer](namer/) | Namer | Finds and names the XDK library functions in a title, transfers names between titles, writes the runtime's hooks |
| [disctools](disctools/) | Disc Tools | Disc images (XGD1-3, xiso), STFS packages, multi-disc merge, XEX info, the decrypted and patched `default.xex` image |
| [harness](harness/) | Test Harness | Repeatable test runs: save snapshots, input routes, log checks, golden frame comparisons, CI exit code |
| [memtrack](memtrack/) | MemTrack | Which code holds the guest heap: allocators described in JSON, hooks generated, report with named caller chains |

Each folder has its own README, tests and notes. The Python tools need Python 3.8+ and only the standard library.
The runtime builds with CMake, clang-cl and Visual Studio 2022 Build Tools.

## Tests

```
py -I -m unittest discover -s namer/tests
py -I -m unittest discover -s disctools/tests
py -I -m unittest discover -s harness/tests
py -I -m unittest discover -s memtrack/tests
memtrack\tests\build_tests.bat <XenonRecomp checkout>
runtime\build.bat <XenonRecomp checkout>    # then runtime\build\xr_tests.exe (see runtime/README.md)
```

## History

The tools were first published as separate repositories (Xbox360-Recomp-Runtime, -Pitfalls, -Namer, -DiscTools,
-TestHarness). They were merged here with their full history; the old repositories are archived and point here.

## License

MIT, see [LICENSE](LICENSE). Third-party notices for the runtime: [runtime/THIRD_PARTY_NOTICES.md](runtime/THIRD_PARTY_NOTICES.md).
