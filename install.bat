@echo off
setlocal EnableExtensions EnableDelayedExpansion

pushd "%~dp0" >nul
set "REPO_ROOT=%CD%"
set "NON_INTERACTIVE=0"
for %%A in (%*) do (
    if /I "%%~A"=="--yes" set "NON_INTERACTIVE=1"
    if /I "%%~A"=="-y" set "NON_INTERACTIVE=1"
    if /I "%%~A"=="--silent" set "NON_INTERACTIVE=1"
)

for /F %%E in ('echo prompt $E^| cmd') do set "ESC=%%E"
set "GREEN=%ESC%[92m"
set "YELLOW=%ESC%[93m"
set "RED=%ESC%[91m"
set "CYAN=%ESC%[96m"
set "RESET=%ESC%[0m"

echo.
echo ================================================================
echo   ClipForge Local 1-Click Installer (Windows)
echo ================================================================
echo.

rem -----------------------------------------------------------------
rem 1. Verify Python 3.12+
rem -----------------------------------------------------------------
set "PYTHON_CMD="
where py >nul 2>&1
if %ERRORLEVEL%==0 (
    py -3.12 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)" >nul 2>&1
    if !ERRORLEVEL!==0 set "PYTHON_CMD=py -3.12"
)
if not defined PYTHON_CMD (
    where python >nul 2>&1
    if !ERRORLEVEL!==0 (
        python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)" >nul 2>&1
        if !ERRORLEVEL!==0 set "PYTHON_CMD=python"
    )
)
if not defined PYTHON_CMD (
    where python3 >nul 2>&1
    if !ERRORLEVEL!==0 (
        python3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)" >nul 2>&1
        if !ERRORLEVEL!==0 set "PYTHON_CMD=python3"
    )
)
if not defined PYTHON_CMD (
    echo %RED%[FAIL]%RESET% Python 3.12+ was not found on PATH.
    echo        Install Python 3.12 via: winget install -e --id Python.Python.3.12
    echo        Or download from: https://www.python.org/downloads/
    goto :fail
)
for /F "delims=" %%V in ('%PYTHON_CMD% -c "import sys; print(f'{sys.version_info[0]}.{sys.version_info[1]}.{sys.version_info[2]}')"') do set "PY_VER=%%V"
echo %GREEN%[OK]%RESET%   Python !PY_VER! (%PYTHON_CMD%)

rem -----------------------------------------------------------------
rem 2. Verify Node.js & npm
rem -----------------------------------------------------------------
where node >nul 2>&1
if not %ERRORLEVEL%==0 (
    echo %RED%[FAIL]%RESET% Node.js was not found on PATH.
    echo        Install Node.js LTS via: winget install -e --id OpenJS.NodeJS.LTS
    goto :fail
)
where npm >nul 2>&1
if not %ERRORLEVEL%==0 (
    echo %RED%[FAIL]%RESET% npm was not found on PATH.
    echo        Reinstall Node.js LTS via: winget install -e --id OpenJS.NodeJS.LTS
    goto :fail
)
for /F "delims=" %%V in ('node --version') do set "NODE_VER=%%V"
echo %GREEN%[OK]%RESET%   Node.js !NODE_VER!

rem -----------------------------------------------------------------
rem 3. Verify Git
rem -----------------------------------------------------------------
where git >nul 2>&1
if %ERRORLEVEL%==0 (
    for /F "delims=" %%V in ('git --version') do set "GIT_VER=%%V"
    echo %GREEN%[OK]%RESET%   !GIT_VER!
) else (
    echo %YELLOW%[WARN]%RESET% Git not found on PATH. Self-updating via launcher will be unavailable.
    echo        Install Git via: winget install -e --id Git.Git
)

rem -----------------------------------------------------------------
rem 4. Verify FFmpeg & ffprobe (offer winget install if missing)
rem -----------------------------------------------------------------
set "HAS_FFMPEG=1"
where ffmpeg >nul 2>&1 || set "HAS_FFMPEG=0"
where ffprobe >nul 2>&1 || set "HAS_FFMPEG=0"

if "!HAS_FFMPEG!"=="0" (
    echo %YELLOW%[WARN]%RESET% FFmpeg / ffprobe not found on PATH.
    where winget >nul 2>&1
    if !ERRORLEVEL!==0 (
        set "DO_FFMPEG=N"
        if "!NON_INTERACTIVE!"=="1" (
            set "DO_FFMPEG=Y"
        ) else (
            set /P "DO_FFMPEG=Install FFmpeg automatically with winget (Gyan.FFmpeg)? [Y/n]: "
            if "!DO_FFMPEG!"=="" set "DO_FFMPEG=Y"
        )
        if /I "!DO_FFMPEG!"=="Y" (
            echo %CYAN%[INFO]%RESET% Installing FFmpeg via winget...
            winget install -e --id Gyan.FFmpeg --accept-package-agreements --accept-source-agreements
            if !ERRORLEVEL!==0 (
                for /F "delims=" %%P in ('powershell -NoProfile -Command "[Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')"') do set "PATH=%%P"
                set "HAS_FFMPEG=1"
                where ffmpeg >nul 2>&1 || set "HAS_FFMPEG=0"
                where ffprobe >nul 2>&1 || set "HAS_FFMPEG=0"
            )
        )
    ) else (
        echo        winget is unavailable. Download FFmpeg from https://www.gyan.dev/ffmpeg/builds/
    )
)

if "!HAS_FFMPEG!"=="1" (
    echo %GREEN%[OK]%RESET%   FFmpeg and ffprobe detected
) else (
    echo %YELLOW%[WARN]%RESET% FFmpeg / ffprobe still not visible in this shell. If just installed, restart your terminal.
)

rem -----------------------------------------------------------------
rem 5. Create / reuse .venv & install Python dependencies
rem -----------------------------------------------------------------
echo.
if not exist ".venv\Scripts\python.exe" (
    echo %CYAN%[STEP]%RESET% Creating Python virtual environment in .venv...
    %PYTHON_CMD% -m venv .venv
    if not !ERRORLEVEL!==0 (
        echo %RED%[FAIL]%RESET% Failed to create .venv.
        goto :fail
    )
) else (
    echo %GREEN%[OK]%RESET%   Reusing existing .venv
)

echo %CYAN%[STEP]%RESET% Upgrading pip and installing Python requirements...
".venv\Scripts\python.exe" -m pip install --upgrade pip
if not %ERRORLEVEL%==0 (
    echo %RED%[FAIL]%RESET% Failed to upgrade pip.
    goto :fail
)

".venv\Scripts\python.exe" -m pip install -r requirements.txt
if not %ERRORLEVEL%==0 (
    echo %RED%[FAIL]%RESET% Failed to install requirements.txt.
    goto :fail
)

".venv\Scripts\python.exe" -m pip install -e .
if not %ERRORLEVEL%==0 (
    echo %RED%[FAIL]%RESET% Failed to install ClipForge package in editable mode.
    goto :fail
)

rem -----------------------------------------------------------------
rem 6. Install web/ npm dependencies
rem -----------------------------------------------------------------
if exist "web\package.json" (
    echo.
    echo %CYAN%[STEP]%RESET% Installing Web Studio npm dependencies in web\...
    pushd web >nul
    call npm install --no-audit --no-fund
    set "NPM_ERR=!ERRORLEVEL!"
    popd >nul
    if not "!NPM_ERR!"=="0" (
        echo %RED%[FAIL]%RESET% npm install failed in web\.
        goto :fail
    )
    echo %GREEN%[OK]%RESET%   web\node_modules ready
)

rem -----------------------------------------------------------------
rem 7. Initialize .env safely (never overwrite existing .env)
rem -----------------------------------------------------------------
if exist ".env" (
    echo %GREEN%[OK]%RESET%   Existing .env preserved ^(not overwritten^)
) else if exist ".env.example" (
    copy ".env.example" ".env" >nul
    echo %GREEN%[OK]%RESET%   Created .env from .env.example ^(populate your API keys when ready^)
) else (
    echo %YELLOW%[WARN]%RESET% .env.example not found; skipping .env creation.
)

rem -----------------------------------------------------------------
rem 8. Run System Doctor verification
rem -----------------------------------------------------------------
echo.
echo %CYAN%[STEP]%RESET% Running ClipForge System Doctor...
echo.
".venv\Scripts\python.exe" scripts\local_doctor.py
set "DOC_ERR=!ERRORLEVEL!"

if "!DOC_ERR!"=="0" (
    echo.
    echo %GREEN%================================================================%RESET%
    echo %GREEN%  Ready to launch! Run ClipForge.bat to open Web Studio or CLI.%RESET%
    echo %GREEN%================================================================%RESET%
    echo.
    if "!NON_INTERACTIVE!"=="0" pause
    popd >nul
    exit /b 0
) else (
    echo.
    echo %YELLOW%Setup finished, but System Doctor reported items that need attention.%RESET%
    echo.
    if "!NON_INTERACTIVE!"=="0" pause
    popd >nul
    exit /b !DOC_ERR!
)

:fail
echo.
echo %RED%ClipForge installation aborted. Fix the error above and re-run install.bat.%RESET%
echo.
if "!NON_INTERACTIVE!"=="0" pause
popd >nul
exit /b 1
