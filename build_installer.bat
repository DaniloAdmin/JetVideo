@echo off
setlocal
cd /d "%~dp0"
if not exist "dist\JetVideo.exe" (
    echo Build dist\JetVideo.exe before building the installer.
    exit /b 1
)
if not defined JETVIDEO_ISCC if exist "%ProgramW6432%\Inno Setup 7\ISCC.exe" set "JETVIDEO_ISCC=%ProgramW6432%\Inno Setup 7\ISCC.exe"
if not defined JETVIDEO_ISCC if exist "%ProgramFiles%\Inno Setup 7\ISCC.exe" set "JETVIDEO_ISCC=%ProgramFiles%\Inno Setup 7\ISCC.exe"
if not defined JETVIDEO_ISCC if exist "%ProgramFiles(x86)%\Inno Setup 7\ISCC.exe" set "JETVIDEO_ISCC=%ProgramFiles(x86)%\Inno Setup 7\ISCC.exe"
if not defined JETVIDEO_ISCC if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "JETVIDEO_ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined JETVIDEO_ISCC for %%I in (ISCC.exe) do if not "%%~$PATH:I"=="" set "JETVIDEO_ISCC=%%~$PATH:I"
if not defined JETVIDEO_ISCC (
    echo Install Inno Setup 6.7.1 or set JETVIDEO_ISCC to the compiler path.
    exit /b 1
)
"%JETVIDEO_ISCC%" %* installer.iss
exit /b %errorlevel%
