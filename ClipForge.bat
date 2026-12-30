@echo off
setlocal EnableExtensions EnableDelayedExpansion

pushd "%~dp0" >nul
set "REPO_ROOT=%CD%"
set "MODE="

if /I "%~1"=="--studio" set "MODE=STUDIO"
if /I "%~1"=="--cli" set "MODE=CLI"
if /I "%~1"=="--doctor" set "MODE=DOCTOR"
if /I "%~1"=="--update" set "MODE=UPDATE"

for /F %%E in ('echo prompt $E^| cmd') do set "ESC=%%E"
set "GREEN=%ESC%[92m"
set "YELLOW=%ESC%[93m"
set "RED=%ESC%[91m"
set "CYAN=%ESC%[96m"
set "BOLD=%ESC%[1m"
set "RESET=%ESC%[0m"

rem -----------------------------------------------------------------
rem Auto-bootstrap if .venv or web\node_modules is missing
rem -----------------------------------------------------------------
set "NEEDS_INSTALL=0"
if not exist ".venv\Scripts\python.exe" set "NEEDS_INSTALL=1"
if exist "web\package.json" (
    if not exist "web\node_modules" set "NEEDS_INSTALL=1"
)

if "!NEEDS_INSTALL!"=="1" (
    echo.
    echo %YELLOW%[SETUP]%RESET% ClipForge local environment is not initialized yet ^(.venv or web\node_modules missing^).
    if defined MODE (
        echo %CYAN%[INFO]%RESET%  Running install.bat --yes automatically...
        call "%REPO_ROOT%\install.bat" --yes
        if not !ERRORLEVEL!==0 goto :bootstrap_failed
    ) else (
        set "RUN_INST=Y"
        set /P "RUN_INST=Run 1-click installer (install.bat) now? [Y/n]: "
        if /I "!RUN_INST!"=="N" (
            echo Cannot launch ClipForge until dependencies are installed.
            pause
            popd >nul
            exit /b 1
        )
        call "%REPO_ROOT%\install.bat" --yes
        if not !ERRORLEVEL!==0 goto :bootstrap_failed
    )
)

if /I "!MODE!"=="STUDIO" goto :launch_studio
if /I "!MODE!"=="CLI" goto :launch_cli
if /I "!MODE!"=="DOCTOR" goto :run_doctor_once
if /I "!MODE!"=="UPDATE" goto :update_clipforge_once

:menu
cls
echo.
echo ================================================================
echo   %BOLD%ClipForge Launcher%RESET%
echo   Workspace: %REPO_ROOT%
echo ================================================================
echo.
echo   [1] Launch ClipForge Web Studio + Local API
echo   [2] Run Manual / Pipeline CLI
echo   [3] Run System Doctor
echo   [4] Update ClipForge ^(git pull + sync dependencies^)
echo   [0] Exit
echo.
set "CHOICE="
set /P "CHOICE=Select an option [1-4, 0]: "

if "%CHOICE%"=="1" goto :launch_studio_menu
if "%CHOICE%"=="2" goto :launch_cli_menu
if "%CHOICE%"=="3" goto :run_doctor_menu
if "%CHOICE%"=="4" goto :update_clipforge_menu
if "%CHOICE%"=="0" goto :done
echo %YELLOW%Invalid selection.%RESET%
timeout /t 1 >nul
goto :menu

:launch_studio
".venv\Scripts\python.exe" "%REPO_ROOT%\scripts\launch_studio.py" --root "%REPO_ROOT%"
set "RC=!ERRORLEVEL!"
if not "!RC!"=="0" (
    echo.
    echo %RED%ClipForge Studio exited with code !RC!.%RESET%
    pause
)
popd >nul
exit /b !RC!

:launch_studio_menu
".venv\Scripts\python.exe" "%REPO_ROOT%\scripts\launch_studio.py" --root "%REPO_ROOT%"
echo.
pause
goto :menu

:launch_cli
call :cli_session
popd >nul
exit /b !ERRORLEVEL!

:launch_cli_menu
call :cli_session
goto :menu

:cli_session
echo.
echo %CYAN%ClipForge Pipeline & Manual CLI%RESET%
echo Examples:
echo   clipforge manual --url "https://www.youtube.com/watch?v=VIDEO_ID"
echo   clipforge scan --channel IShowSpeed
echo   clipforge analytics-sync --range 28d --dry-run
echo   clipforge doctor
echo.
set "CLI_INPUT="
set /P "CLI_INPUT=Enter a YouTube URL (for manual clip), a clipforge command, or press Enter for an activated shell: "
if "!CLI_INPUT!"=="" (
    echo.
    echo %GREEN%Opening activated ClipForge shell. Type 'exit' to return.%RESET%
    cmd /K "call "%REPO_ROOT%\.venv\Scripts\activate.bat" && cd /d "%REPO_ROOT%""
    exit /b 0
)
echo !CLI_INPUT! | findstr /R /I "^https\?://" >nul
if !ERRORLEVEL!==0 (
    ".venv\Scripts\python.exe" -m clipforge.cli manual --url "!CLI_INPUT!"
    pause
    exit /b !ERRORLEVEL!
)
set "FIRST_WORD="
for /F "tokens=1" %%W in ("!CLI_INPUT!") do set "FIRST_WORD=%%W"
if /I "!FIRST_WORD!"=="clipforge" (
    set "REST_ARGS=!CLI_INPUT:~9!"
    ".venv\Scripts\python.exe" -m clipforge.cli !REST_ARGS!
) else (
    ".venv\Scripts\python.exe" -m clipforge.cli !CLI_INPUT!
)
pause
exit /b !ERRORLEVEL!

:run_doctor_once
".venv\Scripts\python.exe" "%REPO_ROOT%\scripts\local_doctor.py" --root "%REPO_ROOT%"
set "RC=!ERRORLEVEL!"
pause
popd >nul
exit /b !RC!

:run_doctor_menu
echo.
".venv\Scripts\python.exe" "%REPO_ROOT%\scripts\local_doctor.py" --root "%REPO_ROOT%"
echo.
pause
goto :menu

:update_clipforge_once
call :do_update
set "RC=!ERRORLEVEL!"
pause
popd >nul
exit /b !RC!

:update_clipforge_menu
call :do_update
echo.
pause
goto :menu

:do_update
echo.
echo %CYAN%[UPDATE]%RESET% Checking repository state...
where git >nul 2>&1
if not !ERRORLEVEL!==0 (
    echo %RED%[FAIL]%RESET% Git is required to update ClipForge.
    exit /b 1
)
set "DIRTY="
for /F "delims=" %%L in ('git status --porcelain') do set "DIRTY=1"
if defined DIRTY (
    echo %YELLOW%[ABORT]%RESET% Local repository has uncommitted changes:
    git status --short
    echo.
    echo Commit or stash your local changes before updating ClipForge.
    exit /b 1
)
echo %CYAN%[STEP]%RESET% Pulling latest main ^(fast-forward only^)...
git pull --ff-only origin main
if not !ERRORLEVEL!==0 (
    echo %RED%[FAIL]%RESET% git pull --ff-only origin main failed. Check your branch or network connection.
    exit /b 1
)
echo %CYAN%[STEP]%RESET% Syncing Python dependencies...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if not !ERRORLEVEL!==0 exit /b 1
".venv\Scripts\python.exe" -m pip install -e .
if not !ERRORLEVEL!==0 exit /b 1
if exist "web\package.json" (
    echo %CYAN%[STEP]%RESET% Syncing Web Studio npm dependencies...
    pushd web >nul
    call npm install --no-audit --no-fund
    set "NPM_RC=!ERRORLEVEL!"
    popd >nul
    if not "!NPM_RC!"=="0" exit /b 1
)
echo %CYAN%[STEP]%RESET% Verifying environment with System Doctor...
".venv\Scripts\python.exe" "%REPO_ROOT%\scripts\local_doctor.py" --root "%REPO_ROOT%"
exit /b !ERRORLEVEL!

:bootstrap_failed
echo.
echo %RED%Bootstrap installation failed. Fix the error above and retry.%RESET%
pause
popd >nul
exit /b 1

:done
popd >nul
exit /b 0
