cmake_minimum_required(VERSION 3.20)
project(Xbox360RecompRuntime VERSION 0.1.0 LANGUAGES CXX C)

# Shared Xbox 360 kernel/XAM runtime for XenonRecomp ports (Windows, clang-cl).
#
# Use from a game: add_subdirectory(<this repo> xr) after setting
#   XR_GENERATED_DIR  the game's XenonRecomp output (ppc_config.h, ppc_context.h)
#   XR_SIMDE_DIR      XenonRecomp's thirdparty/simde (ppc_context.h needs it)
# then link xr_runtime. Standalone (this repo's tests): set XR_XENON_DIR to a XenonRecomp checkout; the tests use
# tests/ppc_config.h and XenonUtils/ppc_context.h.

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(PROJECT_IS_TOP_LEVEL)
    set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
endif()

set(XR_GENERATED_DIR "" CACHE PATH "Game's XenonRecomp output folder (ppc_config.h, ppc_context.h)")
set(XR_XENON_DIR "" CACHE PATH "XenonRecomp checkout (standalone builds and tests)")
set(XR_SIMDE_DIR "" CACHE PATH "simde include folder (default: XR_XENON_DIR/thirdparty/simde)")
set(XR_FFMPEG_BUILD "" CACHE PATH "Configured FFmpeg n7.1 build folder for XMA decoding (empty: silent XMA)")
set(XR_SDL3_TARGET "" CACHE STRING "Existing SDL3 target to link for SDL gamepads (e.g. SDL3::SDL3-static; empty: XInput only)")

if(NOT XR_SIMDE_DIR AND XR_XENON_DIR)
    set(XR_SIMDE_DIR "${XR_XENON_DIR}/thirdparty/simde")
endif()
set(XR_PPC_INCLUDES "")
if(XR_GENERATED_DIR)
    list(APPEND XR_PPC_INCLUDES "${XR_GENERATED_DIR}")
elseif(XR_XENON_DIR)
    list(APPEND XR_PPC_INCLUDES "${CMAKE_CURRENT_SOURCE_DIR}/tests/ppc" "${XR_XENON_DIR}/XenonUtils")
else()
    message(FATAL_ERROR "Set XR_GENERATED_DIR (a game's generated/) or XR_XENON_DIR (XenonRecomp, standalone)")
endif()
if(XR_SIMDE_DIR)
    list(APPEND XR_PPC_INCLUDES "${XR_SIMDE_DIR}")
endif()

set(XR_DEFINES NOMINMAX WIN32_LEAN_AND_MEAN _CRT_SECURE_NO_WARNINGS)

# XMA decoder: FFmpeg (LGPL-2.1+, not part of this repo) when XR_FFMPEG_BUILD is set, else a null decoder.
if(XR_FFMPEG_BUILD AND EXISTS "${XR_FFMPEG_BUILD}/config.h")
    include("${CMAKE_CURRENT_SOURCE_DIR}/ffmpeg_xma.cmake")
else()
    add_library(xr_xma STATIC src/xma_null.c)
endif()

# Everything except guest memory setup (tests bring their own heaps and g_base).
add_library(xr_core STATIC
    src/config.cpp
    src/audio.cpp
    src/content.cpp
    src/fibers.cpp
    src/fs.cpp
    src/guest_time.cpp
    src/import_stub.cpp
    src/imports.cpp
    src/input.cpp
    src/kernel.cpp
    src/launch.cpp
    src/loader.cpp
    src/memory.cpp
    src/module.cpp
    src/net.cpp
    src/pad.cpp
    src/thread_context.cpp
    src/title.cpp
    src/watchdog.cpp
    src/xam.cpp
    src/xma.cpp
    src/xma_xaudio.cpp)
target_include_directories(xr_core PUBLIC include ${XR_PPC_INCLUDES} PRIVATE src)
target_compile_definitions(xr_core PUBLIC ${XR_DEFINES})
target_compile_options(xr_core PRIVATE /clang:-march=sandybridge -fno-strict-aliasing /fp:strict)
target_link_libraries(xr_core PUBLIC xr_xma bcrypt winmm xinput xaudio2)
if(XR_SDL3_TARGET)
    target_link_libraries(xr_core PUBLIC ${XR_SDL3_TARGET})
    target_compile_definitions(xr_core PRIVATE SCDA_HAVE_SDL3)
endif()

# The library a game links: core + guest address space, heaps and the log.
add_library(xr_runtime STATIC src/guest_memory.cpp)
target_compile_options(xr_runtime PRIVATE /clang:-march=sandybridge -fno-strict-aliasing /fp:strict)
target_link_libraries(xr_runtime PUBLIC xr_core)

if(PROJECT_IS_TOP_LEVEL)
    enable_testing()
    add_executable(xr_tests
        tests/test_main.cpp
        tests/test_alloc_tracker.cpp
        tests/test_audio.cpp
        tests/test_content.cpp
        tests/test_fs.cpp
        tests/test_import_stub.cpp
        tests/test_input.cpp
        tests/test_launch.cpp
        tests/test_loader.cpp
        tests/test_memory.cpp
        tests/test_module.cpp
        tests/test_thread_context.cpp
        tests/test_time.cpp
        tests/test_watchdog.cpp
        tests/test_xam.cpp
        tests/test_xma.cpp
        tests/xma_fake_decoder.c)
    target_include_directories(xr_tests PRIVATE tests src)
    target_compile_options(xr_tests PRIVATE /clang:-march=sandybridge)
    target_compile_definitions(xr_tests PRIVATE SCDA_TESTS XR_TESTS)
    target_link_libraries(xr_tests PRIVATE xr_core)
    add_test(NAME xr_tests COMMAND xr_tests)
endif()
