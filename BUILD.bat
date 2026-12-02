@echo off
setlocal
rem ==========================================================================
rem  Tokyo Jungle Recompiled - automatic build
rem
rem  Put this file in a folder together with:
rem    - the extracted game folder (with USRDIR and PARAM.SFO inside)
rem    - the file UP9000-NPUA80523_00-TOKYOJUNGLE00001.rap
rem  and double-click it. When it finishes, TokyoJungle.exe is in this folder.
rem
rem  Options (passed on to scripts\tj_build_all.ps1): -Rebuild, -Game <folder>,
rem  -Progress. TJ_NO_PAUSE=1 ends without "pause" (RecompLauncher setup).
rem ==========================================================================
set "ROOT=%~dp0"
set "REPO=https://github.com/SilvioDiaz/tokyojungle.git"
if defined TJ_REPO set "REPO=%TJ_REPO%"
set "SRC=%ROOT%.build\tokyojungle"

where git >nul 2>nul
if errorlevel 1 (
    echo Installing Git...
    winget install -e --id Git.Git --silent --accept-package-agreements --accept-source-agreements --disable-interactivity
    set "PATH=%PATH%;%ProgramFiles%\Git\cmd"
)

if not exist "%SRC%\.git" (
    echo Downloading the project from %REPO% ...
    git clone -q "%REPO%" "%SRC%" || goto :erro
) else (
    echo Updating the project...
    git -C "%SRC%" pull -q --ff-only
    if errorlevel 1 (
        echo.
        echo WARNING: could not download the new version. Building the copy already
        echo here. To download everything again, delete the .build folder.
        echo.
    )
)

powershell -NoProfile -ExecutionPolicy Bypass -File "%SRC%\scripts\tj_build_all.ps1" -Root "%ROOT%." %*
if errorlevel 1 goto :erro
echo.
if not defined TJ_NO_PAUSE pause
exit /b 0

:erro
echo.
echo The build stopped with an error. See build.log in this folder.
if not defined TJ_NO_PAUSE pause
exit /b 1
