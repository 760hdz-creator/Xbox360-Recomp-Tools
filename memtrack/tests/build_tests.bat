@echo off
rem Builds and runs the core tests; with a XenonRecomp checkout, also compiles the generated example hooks
rem against runtime/ (syntax check only: no recompiled game is linked).
rem Usage: tests\build_tests.bat [XenonRecomp checkout]
call "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
set PATH=C:\Program Files\LLVM\bin;%PATH%
cd /d "%~dp0.."
if not exist build mkdir build
clang-cl /nologo /std:c++17 /EHsc /O2 /W3 /Iinclude tests\test_core.cpp /Febuild\test_core.exe /Fobuild\ || exit /b 1
build\test_core.exe || exit /b 1
if "%~1"=="" exit /b 0
py -I memtrack_gen.py tests\generated_check.json --out build\generated_check.cpp || exit /b 1
clang-cl /nologo /std:c++20 /EHsc /Zs -march=sandybridge /Iinclude /I..\runtime\include /I..\runtime\tests\ppc ^
    /I"%~1\XenonUtils" /I"%~1\thirdparty\simde" build\generated_check.cpp || exit /b 1
echo generated hooks compile
