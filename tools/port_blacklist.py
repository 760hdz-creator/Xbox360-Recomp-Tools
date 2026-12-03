"""Turn a Blacklist 360 checkout (runtime/, at commit 6069daf) into a consumer of Xbox360-Recomp-Runtime.

usage: py -I tools/port_blacklist.py <bl checkout> <library repo>
Then: tools/gen_import_stubs.py for runtime/src/imports_stubs.cpp, tools/list_imports.py for import_vars.inc.
The migration recipe for when Blacklist switches to this library; also how the proof build was made.
"""
import re
import sys
from pathlib import Path

bl, lib = Path(sys.argv[1]), Path(sys.argv[2]).resolve()
rt = bl / "runtime"
src, inc = rt / "src", rt / "include"

MOVED_SRC = ["memory", "kernel", "imports", "xam", "fs", "content", "fibers", "thread_context", "title", "guest_time",
             "xma", "audio", "loader", "module", "import_stub", "launch", "watchdog", "net", "pad", "input"]
MOVED_C = ["xma_ffmpeg.c", "xma_null.c", "xma_decoder.h", "xma_frames.h"]
MOVED_H = ["runtime", "title", "thread_context", "guest_heap", "alloc_tracker", "guest_time", "module", "image_loader",
           "launch", "watchdog", "perf", "pad", "input"]


def read(p):
    return p.read_text(encoding="utf-8").replace("\r\n", "\n")


def write(p, t):
    p.write_text(t, encoding="utf-8", newline="\n")


def sub(t, a, b, path):
    if a not in t:
        sys.exit(f"{path}: not found: {a[:70]!r}")
    return t.replace(a, b)


# Keep the old copies' game-specific parts before deleting them.
old_memory = read(src / "memory.cpp")
gear = old_memory[old_memory.index("// Who asks the Gear pool"):old_memory.index("// NtAllocateVirtualMemory(u32* BaseAddress")]
old_fs = read(src / "fs.cpp")
prompt = old_fs[old_fs.index("// Screens\\<lang>\\Continue.bmp bakes in"):old_fs.index("static uint32_t OpenFile(")]

for n in MOVED_SRC:
    (src / f"{n}.cpp").unlink()
for n in MOVED_C:
    (src / n).unlink()
for n in MOVED_H:
    write(inc / f"{n}.h", f"// Moved to Xbox360-Recomp-Runtime.\n#pragma once\n#include <xr/{n}.h>\n")
# The game's code also wants its own recompiled function declarations from runtime.h.
write(inc / "runtime.h", "// Moved to Xbox360-Recomp-Runtime.\n#pragma once\n#include <xr/runtime.h>\n#include <ppc_recomp_shared.h>\n")

hooks = '''// Blacklist 360's side of Xbox360-Recomp-Runtime: XrConfig values and hooks, the title's own XAPI
// SwitchToFiber, and the Gear allocator attribution (guest addresses: default.xex TU3).
#include <windows.h>
#include <algorithm>
#include <filesystem>
#include <fstream>
#include <vector>
#include <xr/config.h>
#include <xr/fibers.h>
#include <xr/runtime.h>
#include <gpu/frame_queue.h>
#include <pad.h>
#include <prompts.h>
#include <settings.h>

''' + gear + '''
''' + prompt + '''
// XAPI SwitchToFiber (TU3 image), replaced by the runtime's host-fiber version.
extern "C" PPC_FUNC(__imp__sub_834ED760);
PPC_FUNC(sub_834ED760) { XrSwitchToFiber(ctx, base); }

// XAPI DeleteFiber (TU3 image): the runtime forgets the host fiber first.
extern "C" PPC_FUNC(__imp__sub_834E44A0);
PPC_FUNC(sub_834E44A0)
{
    XrDeleteFiber(ctx);
    __imp__sub_834E44A0(ctx, base);
}

// The caller of XAPI VirtualAlloc/VirtualFree (sub_834E3F00, frame 96): its caller's lr at r1+88.
static uint32_t BlAllocTag(const PPCContext& ctx)
{
    return uint32_t(ctx.lr) == 0x834E3F24 ? GuestLoad32(ctx.r1.u32 + 88) : uint32_t(ctx.lr);
}

static void BlOnVirtualAlloc(const PPCContext& ctx, uint32_t want, uint32_t, uint32_t size)
{
    if (!want && uint32_t(ctx.lr) == 0x834E3F24 && GuestLoad32(ctx.r1.u32 + 88) == 0x824CCC8C)
        GearAttribute(ctx.r1.u32, size);
}

void BlConfigure()
{
    XrTitleConfig& c = XrConfig();
    c.imageSize = 0x2160000;
    c.entryPoint = 0x834DE088;
    c.imageSha256 = SCDA_EXPECTED_IMAGE_SHA256;
    c.language = GameLanguage();
    const InputSettings input = LoadInputSettings(SettingsPath());
    c.sdlGamepads = input.sdlGamepads;
    c.mouseLook = input.mouseLook;
    c.mouseSensitivity = input.mouseSensitivity;
    c.mouseInvertY = input.mouseInvertY;
    c.allocTag = BlAllocTag;
    c.onVirtualAlloc = BlOnVirtualAlloc;
    c.onOutOfMemory = GearAttributionDump;
    c.rewriteHostPath = PromptScreenPath;
    c.frameCount = [] { return uint64_t(Frames().FramesEnded()); };
    c.onInputDevice = [](int kind, bool pad, bool keyboard) { PromptNoteInput(PadKind(kind), pad, keyboard); };
}
'''
hooks = hooks.replace("static void GearAttribute(", "static void GearAttribute(")
hooks = hooks.replace('XrEnv("NO_GEAR_STACKS")', 'XrEnv("NO_GEAR_STACKS")')
write(src / "bl_hooks.cpp", hooks)

# xma_blacklist.cpp: voice-set API from the library header.
x = read(src / "xma_blacklist.cpp")
x = re.sub(r"\nvoid Xma(EnsureArray|KickVoiceSet|LockVoiceSet)\([^)]*\);", "", x)
x = x.replace("#include <runtime.h>", "#include <xr/runtime.h>\n#include <xr/xma.h>")
write(src / "xma_blacklist.cpp", x)

# main.cpp: guest memory, heaps and the log come from the library.
m = read(src / "main.cpp")
a, b = m.index("uint8_t* g_base;"), m.index("void FsVerifyReads();")
m = m[:a] + '''extern std::string g_gameDir;
void BlConfigure();

// Data imports from tools/list_imports.py (generated per title).
#define X(lib, ordinal, name, va) { #name, va },
static const XrDataImport kDataImports[] = {
#include "import_vars.inc"
};
#undef X

''' + m[b:]
m = sub(m, "#include <watchdog.h>\n", "#include <watchdog.h>\n#include <gpu/draw_state.h>\n#include <xr/config.h>\n#include <xr/memory.h>\n", "main.cpp")
a = m.index("    // Title heaps: stack guard pages back to read/write")
b = m.index("    g_xexHeader = 0;", a)
m = m[:a] + "    XrResetGuestHeaps();\n" + m[b:]
m = sub(m, "    InitDataImports();", "    XrInitDataImports(kDataImports, std::size(kDataImports));", "main.cpp")
m = re.sub(r'    g_log = fopen\(\(std::string\(exeDir\) \+ "\\\\scda\.log"\)\.c_str\(\), "w"\);',
           '    RuntimeLogOpen((std::string(exeDir) + "\\\\scda.log").c_str());\n    BlConfigure();', m)
m = sub(m, "    if (!InitMemory())", "    g_physicalViewsCommitted = true; // XrInitGuestMemory maps one committed section per view\n    if (!XrInitGuestMemory())", "main.cpp")
write(src / "main.cpp", m)

# CMake: drop the moved sources and the FFmpeg target, build and link the library.
c = read(rt / "CMakeLists.txt")
for n in MOVED_SRC:
    c = c.replace(f"    src/{n}.cpp\n", "")
c = c.replace("    src/imports_stubs.cpp\n", "    src/imports_stubs.cpp\n    src/bl_hooks.cpp\n")
c = sub(c, '''if(EXISTS "${FFMPEG_BUILD}/config.h")
    include("${CMAKE_CURRENT_SOURCE_DIR}/ffmpeg_xma.cmake")
else()
    add_library(scda_xma STATIC src/xma_null.c)
endif()''', '''# Xbox360-Recomp-Runtime: kernel/XAM/fs/content/input/XMA/fibers/memory (proof build).''', "CMakeLists.txt")
c = c.replace(" xaudio2 scda_xma)", " xaudio2 xr_runtime)")
i = c.index("# Tests: ctest --test-dir runtime/build")
c = c[:i] + """# Tests: the runtime's own tests live in Xbox360-Recomp-Runtime (proof build skips scda_tests).

# XenosRecomp fork (MIT): fmt header-only from XenonRecomp's thirdparty.
target_include_directories(scda PRIVATE "${XENON_ROOT}/thirdparty/fmt/include")
target_compile_definitions(scda PRIVATE FMT_HEADER_ONLY SCDA_VERSION="${PROJECT_VERSION}" SCDA_UPDATE_REPO="${SCDA_UPDATE_REPO}")
"""
c = c.replace('''# Dear ImGui (MIT''', f'''set(XR_GENERATED_DIR "${{GENERATED}}" CACHE PATH "" FORCE)
set(XR_SIMDE_DIR "${{XENON_ROOT}}/thirdparty/simde" CACHE PATH "" FORCE)
if(EXISTS "${{FFMPEG_BUILD}}/config.h")
    set(XR_FFMPEG_BUILD "${{FFMPEG_BUILD}}" CACHE PATH "" FORCE)
endif()
if(TARGET SDL3::SDL3-static)
    set(XR_SDL3_TARGET SDL3::SDL3-static CACHE STRING "" FORCE)
endif()
add_subdirectory("{lib.as_posix()}" xr)
target_include_directories(xr_core PRIVATE "${{CMAKE_CURRENT_SOURCE_DIR}}/include")
target_compile_definitions(xr_core PUBLIC $<$<BOOL:${{BL_TRACY}}>:BL_TRACY>)

# Dear ImGui (MIT''', 1)
write(rt / "CMakeLists.txt", c)
print("ported")
