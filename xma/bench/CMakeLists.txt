# xma_bench: offline XMA decode with the runtime's decoder (runtime/src/xma_ffmpeg.c on FFmpeg n7.1, LGPL-2.1+,
# not part of this repo). Configure with -DXR_FFMPEG_BUILD=<configured FFmpeg n7.1 build folder>, as for the
# runtime (see runtime/README.md, XMA audio).
cmake_minimum_required(VERSION 3.20)
project(xma_bench C CXX)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded")
add_compile_options(/fp:strict)
set(XR_FFMPEG_BUILD "" CACHE PATH "Configured FFmpeg n7.1 build folder")
if(NOT XR_FFMPEG_BUILD OR NOT EXISTS "${XR_FFMPEG_BUILD}/config.h")
    message(FATAL_ERROR "Set XR_FFMPEG_BUILD to a configured FFmpeg n7.1 build folder (see runtime/README.md)")
endif()
set(XR_RUNTIME "${CMAKE_CURRENT_SOURCE_DIR}/../../runtime")
include("${XR_RUNTIME}/ffmpeg_xma.cmake")
add_executable(xma_bench xma_bench.cpp)
target_include_directories(xma_bench PRIVATE "${XR_RUNTIME}/src")
target_link_libraries(xma_bench PRIVATE xr_xma bcrypt)
