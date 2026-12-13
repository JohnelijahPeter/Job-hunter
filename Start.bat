@echo off
setlocal EnableExtensions

set "BASE_DIR=%~dp0"
if "%BASE_DIR:~-1%"=="\" set "BASE_DIR=%BASE_DIR:~0,-1%"
set "EXE_PATH=%BASE_DIR%\JobHunter\JobHunter.exe"
set "STAGE_EXE=%BASE_DIR%\release_stage\JobHunter-Windows-x64\JobHunter\JobHunter.exe"
set "SOURCE_MAIN=%BASE_DIR%\jobhunter\__main__.py"
set "LOG_FILE=%LOCALAPPDATA%\JobHunter\logs\startup.log"

if not exist "%LOCALAPPDATA%\JobHunter\logs" (
    mkdir "%LOCALAPPDATA%\JobHunter\logs" >nul 2>&1
)

if exist "%EXE_PATH%" (
    set "TARGET_EXE=%EXE_PATH%"
    set "TARGET_DIR=%BASE_DIR%\JobHunter"
    goto :launch_exe
)

if exist "%STAGE_EXE%" (
    set "TARGET_EXE=%STAGE_EXE%"
    set "TARGET_DIR=%BASE_DIR%\release_stage\JobHunter-Windows-x64\JobHunter"
    goto :launch_exe
)

if exist "%SOURCE_MAIN%" (
    goto :try_source_python
)

echo.
echo [Job Hunter] Could not find "%EXE_PATH%".
echo Please extract the complete JobHunter-Windows-x64.zip archive before running Start.bat.
echo.
pause
exit /b 2

:launch_exe
set "JH_EXE=%TARGET_EXE%"
set "JH_DIR=%TARGET_DIR%"
powershell -NoProfile -WindowStyle Hidden -Command "try { $p = Start-Process -FilePath $env:JH_EXE -WorkingDirectory $env:JH_DIR -PassThru; Start-Sleep -Milliseconds 900; if ($p.HasExited -and $p.ExitCode -ne 0) { exit $p.ExitCode } } catch { exit 1 }"
set "LAUNCH_RC=%ERRORLEVEL%"
if not "%LAUNCH_RC%"=="0" (
    echo.
    echo [Job Hunter] Failed to start (exit code %LAUNCH_RC%).
    echo Check the startup log at: "%LOG_FILE%"
    echo.
    pause
    exit /b %LAUNCH_RC%
)
exit /b 0

:try_source_python
set "JH_DIR=%BASE_DIR%"

for /f "delims=" %%P in ('where pythonw 2^>nul') do (
    if exist "%%~dpPpython.exe" (
        "%%~dpPpython.exe" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
    ) else (
        start "" /wait /b "%%P" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
    )
    if not errorlevel 1 (
        set "JH_PY=%%P"
        goto :launch_python
    )
)

for /f "delims=" %%P in ('where python 2^>nul') do (
    "%%P" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
    if not errorlevel 1 (
        set "JH_PY=%%P"
        goto :launch_python
    )
)

where py >nul 2>&1
if "%ERRORLEVEL%"=="0" (
    py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
    if not errorlevel 1 (
        set "JH_PY=py"
        goto :launch_py_launcher
    )
)

echo.
echo [Job Hunter] Could not find Python 3.10+ or the compiled JobHunter.exe.
echo Either:
echo   1. Download the compiled JobHunter-Windows-x64.zip release (no Python required), OR
echo   2. Install Python 3.11+ (python.org), then double-click Start.bat (or Build-Windows.bat).
echo.
pause
exit /b 2

:launch_python
powershell -NoProfile -WindowStyle Hidden -Command "try { $p = Start-Process -FilePath $env:JH_PY -ArgumentList '-X','utf8','-m','jobhunter' -WorkingDirectory $env:JH_DIR -WindowStyle Hidden -PassThru; Start-Sleep -Milliseconds 1200; if ($p.HasExited -and $p.ExitCode -ne 0) { exit $p.ExitCode } } catch { exit 1 }"
set "LAUNCH_RC=%ERRORLEVEL%"
if not "%LAUNCH_RC%"=="0" (
    echo.
    echo [Job Hunter] Failed to start from source (exit code %LAUNCH_RC%).
    echo Check the startup log at: "%LOG_FILE%"
    echo.
    pause
    exit /b %LAUNCH_RC%
)
exit /b 0

:launch_py_launcher
powershell -NoProfile -WindowStyle Hidden -Command "try { $p = Start-Process -FilePath 'py' -ArgumentList '-3','-X','utf8','-m','jobhunter' -WorkingDirectory $env:JH_DIR -WindowStyle Hidden -PassThru; Start-Sleep -Milliseconds 1200; if ($p.HasExited -and $p.ExitCode -ne 0) { exit $p.ExitCode } } catch { exit 1 }"
set "LAUNCH_RC=%ERRORLEVEL%"
if not "%LAUNCH_RC%"=="0" (
    echo.
    echo [Job Hunter] Failed to start from source (exit code %LAUNCH_RC%).
    echo Check the startup log at: "%LOG_FILE%"
    echo.
    pause
    exit /b %LAUNCH_RC%
)
exit /b 0
