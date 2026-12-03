# xr_xma: the XMA decoder (src/xma_ffmpeg.c) on a static subset of FFmpeg n7.1 (LGPL-2.1+):
# libavutil + the libavcodec objects behind the WMA Pro / XMA2 decoders. Source:
# external/ffmpeg/FFmpeg-n7.1 (github.com/FFmpeg/FFmpeg tag n7.1, unmodified); configuration:
# tools/ffmpeg/configure.bat -> external/ffmpeg/build; source list: tools/ffmpeg/gen_sources.py.
set(FFMPEG_SRC "${XR_FFMPEG_BUILD}/../FFmpeg-n7.1" CACHE PATH "FFmpeg n7.1 source folder")
if(NOT EXISTS "${XR_FFMPEG_BUILD}/sources.cmake")
    message(FATAL_ERROR "XR_FFMPEG_BUILD has no sources.cmake (see the README, XMA audio)")
endif()
include("${XR_FFMPEG_BUILD}/sources.cmake")

# configure leaves libavutil/ffversion.h to make.
if(NOT EXISTS "${XR_FFMPEG_BUILD}/libavutil/ffversion.h")
    file(WRITE "${XR_FFMPEG_BUILD}/libavutil/ffversion.h"
        "#ifndef AVUTIL_FFVERSION_H\n#define AVUTIL_FFVERSION_H\n#define FFMPEG_VERSION \"n7.1\"\n#endif\n")
endif()

add_library(xr_xma STATIC ${FFMPEG_AVUTIL_SOURCES} ${FFMPEG_AVCODEC_SOURCES} "${CMAKE_CURRENT_LIST_DIR}/src/xma_ffmpeg.c")
target_include_directories(xr_xma PRIVATE "${XR_FFMPEG_BUILD}" "${FFMPEG_SRC}" "${CMAKE_CURRENT_LIST_DIR}/src")
# CPPFLAGS from configure's config.mak (msvc toolchain).
target_compile_definitions(xr_xma PRIVATE HAVE_AV_CONFIG_H _ISOC99_SOURCE _FILE_OFFSET_BITS=64
    _LARGEFILE_SOURCE _WIN32_WINNT=0x0600 _USE_MATH_DEFINES _CRT_SECURE_NO_WARNINGS
    _CRT_NONSTDC_NO_WARNINGS)
# Third-party code: its warnings are not ours to fix. /fp:strict (global) is kept.
target_compile_options(xr_xma PRIVATE /w)

