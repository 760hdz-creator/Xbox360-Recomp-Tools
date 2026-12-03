@echo off
rem Builds xex_dump.exe against a built XenonRecomp checkout (XenonUtils.lib, disasm.lib).
rem usage: native\build.bat <XenonRecomp dir>     (VS 2022 Build Tools + LLVM clang-cl)
if "%~1"=="" (echo usage: build.bat ^<XenonRecomp dir^> & exit /b 1)
set "X=%~f1"
if not exist "%X%\build\XenonUtils\XenonUtils.lib" (echo build XenonRecomp first: %X%\build\XenonUtils\XenonUtils.lib not found & exit /b 1)
call "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
set PATH=C:\Program Files\LLVM\bin;%PATH%
cd /d "%~dp0"
clang-cl /nologo /O2 /std:c++20 /EHsc /MT /DNOMINMAX /D_CRT_SECURE_NO_WARNINGS "/I%X%\XenonUtils" "/I%X%\thirdparty\simde" "/I%X%\thirdparty\disasm" xex_dump.cpp /Fe:xex_dump.exe /link "%X%\build\XenonUtils\XenonUtils.lib" "%X%\build\thirdparty\disasm\disasm.lib" bcrypt.lib || exit /b 1
echo built %~dp0xex_dump.exe
