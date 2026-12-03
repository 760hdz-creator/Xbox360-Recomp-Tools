# Third-party notices

Xbox360-Recomp-Runtime is MIT licensed (see `LICENSE`). It contains no third-party source code. It builds with or
refers to:

| Project | License | Use | URL |
|-|-|-|-|
| XenonRecomp (XenonUtils) | MIT | `ppc_context.h` / `ppc_config.h` from the game's recompiled output; the tests use XenonUtils directly. Not vendored. | https://github.com/hedge-dev/XenonRecomp |
| simde | MIT | SIMD intrinsics pulled in by `ppc_context.h`. Not vendored. | https://github.com/simd-everywhere/simde |
| Xenia | BSD-3-Clause | Reference for kernel structures and behaviour (comments say where). No code copied. | https://github.com/xenia-project/xenia |
| FFmpeg (n7.1) | LGPL-2.1+ | Optional XMA decoder (`XR_FFMPEG_BUILD`): libavutil + the WMA Pro / XMA2 decoders, built unmodified from a separate checkout by `ffmpeg_xma.cmake`. A port that ships it must follow the LGPL. | https://ffmpeg.org |
| SDL3 | Zlib | Optional SDL gamepads (`XR_SDL3_TARGET`), linked from the port's own SDL target. | https://github.com/libsdl-org/SDL |
