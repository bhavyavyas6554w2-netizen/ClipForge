@echo off
setlocal EnableExtensions EnableDelayedExpansion

pushd "%~dp0.." >nul
set "REPO_ROOT=%CD%"
set "ISS_FILE=%REPO_ROOT%\installer\ClipForgeSetup.iss"

echo.
echo ================================================================
echo   ClipForge Windows Installer Builder (Inno Setup 6)
echo ================================================================
echo.

set "ISCC_EXE="
where ISCC.exe >nul 2>&1
if %ERRORLEVEL%==0 (
    for /F "delims=" %%P in ('where ISCC.exe') do (
        if not defined ISCC_EXE set "ISCC_EXE=%%P"
    )
)

if not defined ISCC_EXE (
    if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC_EXE=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
)
if not defined ISCC_EXE (
    if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC_EXE=%ProgramFiles%\Inno Setup 6\ISCC.exe"
)
if not defined ISCC_EXE (
    if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC_EXE=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
)

if not defined ISCC_EXE (
    echo [FAIL] Inno Setup 6 compiler ^(ISCC.exe^) was not found.
    echo        Install Inno Setup 6 via:
    echo          winget install -e --id JRSoftware.InnoSetup
    echo        Or download from: https://jrsoftware.org/isdl.php
    popd >nul
    exit /b 1
)

if not exist "%ISS_FILE%" (
    echo [FAIL] Missing script: %ISS_FILE%
    popd >nul
    exit /b 1
)

if not exist "%REPO_ROOT%\dist" mkdir "%REPO_ROOT%\dist"

echo [INFO] Using compiler: %ISCC_EXE%
echo [INFO] Compiling:      %ISS_FILE%
echo.

"%ISCC_EXE%" "%ISS_FILE%"
set "RC=%ERRORLEVEL%"

if not "%RC%"=="0" (
    echo.
    echo [FAIL] ISCC compilation failed with exit code %RC%.
    popd >nul
    exit /b %RC%
)

if exist "%REPO_ROOT%\dist\ClipForge-Setup.exe" (
    echo.
    echo [OK] Installer built successfully: dist\ClipForge-Setup.exe
) else (
    echo.
    echo [WARN] ISCC succeeded, check dist\ for output installer.
)

popd >nul
exit /b 0
