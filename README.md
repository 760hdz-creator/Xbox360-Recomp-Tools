# Xbox 360 Recomp Runtime

A shared Xbox 360 kernel and XAM runtime for static recompilation ports built with
[XenonRecomp](https://github.com/hedge-dev/XenonRecomp). Link it into a port and the title's imports
(`NtAllocateVirtualMemory`, `XamContentCreate`, `XMACreateContext`, ...) have working implementations, so a fix
made for one game reaches every game that uses the library.

It comes from three 8gram Labs ports: Splinter Cell: Double Agent, Splinter Cell: Conviction and Splinter Cell:
Blacklist (Xbox 360). The bugs it already handles are written up in
[Xbox 360 Recomp Pitfalls](https://github.com/760hdz-creator/Xbox360-Recomp-Pitfalls).

**Status:** v0, Windows only (clang-cl). 178 of Blacklist 360's 358 imports are implemented here; the rest are
logging stubs generated per game. 76 unit tests, none of which need game files.

> Only download from the official [Forge](https://git.8gramlabs.com/8gramlabs/Xbox360-Recomp-Runtime),
> [GitLab](https://gitlab.com/octagram-labs-group/Xbox360-Recomp-Runtime) or
> [GitHub](https://github.com/760hdz-creator/Xbox360-Recomp-Runtime) repositories (releases pages once there are
> releases), or from recomp launcher sites like [RecompLauncher](https://recomplauncher.com) or
> [Quiver](https://github.com/tgeorgiadis/quiver).

## What is in it

| Area | Files | Highlights |
|-|-|-|
| Memory | `memory.cpp`, `guest_memory.cpp` | 4 GB guest space with physical memory mirrored at 0xA0000000 / 0xC0000000, page-aligned virtual allocations, 4 KB-page low heap, console-like `MmQueryStatistics`, real `NtQueryVirtualMemory`, allocation tags for out-of-memory reports |
| Threads | `kernel.cpp`, `thread_context.cpp`, `title.cpp`, `fibers.cpp` | Kernel objects and waits, static TLS from the XEX header, XAPI fibers on host fibers, in-process title relaunch |
| Files | `fs.cpp`, `content.cpp` | `Nt*File` over a host folder, delete-on-close, directory enumeration, XContent saves |
| XAM | `xam.cpp`, `imports.cpp`, `module.cpp`, `launch.cpp` | Local profile and settings persistence, XNotify startup notifications, enumerators, XLiveBase / XMP messages, XConfig, launch data |
| Input | `input.cpp`, `pad.cpp` | XInput pad 0, SDL3 gamepads (optional), keyboard and mouse mapped to a pad, scripted test input (`XR_AUTOPRESS`) with log/draw-count waits |
| Audio | `xma.cpp`, `audio.cpp` | XMA contexts decoded per frame with exact loops, XAudio render driver clients on XAudio2 |
| Time | `guest_time.cpp` | Timebase, `KeTimeStampBundle`, system time |

Not included: the GPU (each port's renderer differs), UI overlays, settings files, online play.

## Using it in a port

Add it as a subdirectory of your runtime's CMake project and link `xr_runtime`:

```cmake
set(XR_GENERATED_DIR "${GENERATED}")                       # XenonRecomp output: ppc_config.h, ppc_context.h
set(XR_SIMDE_DIR "${XENON_ROOT}/thirdparty/simde")
set(XR_FFMPEG_BUILD "${FFMPEG_BUILD}")                     # optional: configured FFmpeg n7.1 for XMA audio
set(XR_SDL3_TARGET SDL3::SDL3-static)                      # optional: SDL3 gamepads
add_subdirectory(external/Xbox360-Recomp-Runtime xr)
target_link_libraries(my_port PRIVATE xr_runtime)
```

Then in your `main`, in this order:

```cpp
#include <xr/config.h>
#include <xr/memory.h>

XrTitleConfig& c = XrConfig();
c.imageSize = PPC_IMAGE_SIZE;
c.entryPoint = 0x82XXXXXX;                  // from the XEX header
c.imageSha256 = "...";                      // optional: refuse a different image
c.language = 1;                             // English
g_contentDir = ".../content";               // saves
g_profileDir = ".../profile\\";
RuntimeLogOpen("my_port.log");
XrInitGuestMemory();                        // guest space + function table
LoadFlatImage(imagePath, g_base, &sha);     // the decrypted default.xex image
XrInitDataImports(kDataImports, std::size(kDataImports));
// ... create the main thread context (InitThreadContext) and call the entry point.
```

Game-specific behaviour goes through the hooks in [`include/xr/config.h`](include/xr/config.h): allocation
tagging, file path rewrites, frame count, window focus and input-device notifications. Nothing in the library
knows a guest address of any game.

Two things a port does itself, with the tools in `tools/`:

- `list_imports.py <default.xex> <image> <XenonRecomp> <out dir> <code base>` writes `import_vars.inc`, the data
  import list for `XrInitDataImports`.
- `gen_import_stubs.py <generated/> <game src/> <out .cpp>` writes logging stubs for every import that neither the
  library nor the game implements. It stops with an error if both define the same import.

To find those functions in a new title, run
[Xbox 360 Recomp Namer](https://github.com/760hdz-creator/Xbox360-Recomp-Namer): `namer.py scan ... --hooks hooks.cpp`
names them and writes the hook code below, with the title's addresses filled in.

If the title links XAPI fibers or drives XMA through its own XAudio, route those functions to the library with
[`xr/fibers.h`](include/xr/fibers.h) and [`xr/xma.h`](include/xr/xma.h). `examples/` has the Blacklist and
Double Agent versions, and `examples/blacklist_hooks.cpp` is Blacklist 360's whole config file: Blacklist builds
and links against this library with it.

## Environment switches

Debug switches are read as `XR_<name>`, falling back to `SCDA_<name>` for ports that started from the Double Agent
runtime: for example `XR_TRACE_MEM`, `XR_TRACE_SYNC`, `XR_TITLE_MEM_MB`, `XR_AUTOPRESS`, `XR_NO_LOW_HEAP`.

## Building and testing on its own

```
build.bat <path to a XenonRecomp checkout>
build\xr_tests.exe            (all tests)
build\xr_tests.exe xam        (tests whose name contains "xam")
```

Needs Visual Studio 2022 Build Tools and LLVM (clang-cl).

## License

MIT, see [LICENSE](LICENSE). [AUDIT.md](AUDIT.md) records the check that no GPL code (UnleashedRecomp) came along.
Third-party code is listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md); FFmpeg and SDL3 are optional and
not part of this repository.
