@echo off
rem Standalone build + tests (clang-cl/Ninja). Usage: build.bat <XenonRecomp checkout> [cmake --build args]
call "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
set PATH=C:\Program Files\LLVM\bin;%PATH%
cd /d "%~dp0"
if not exist build\build.ninja cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER=clang-cl -DCMAKE_CXX_COMPILER=clang-cl -DXR_XENON_DIR=%1 || exit /b 1
shift
cmake --build build %1 %2 %3 || exit /b 1
