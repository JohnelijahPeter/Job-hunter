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
where pythonw >nul 2>&1
if "%ERRORLEVEL%"=="0" (
    set "JH_PY=pythonw"
    goto :launch_python
)
where python >nul 2>&1
if "%ERRORLEVEL%"=="0" (
    set "JH_PY=python"
    goto :launch_python
)
where py >nul 2>&1
if "%ERRORLEVEL%"=="0" (
    set "JH_PY=py"
    goto :launch_py_launcher
)

echo.
echo [Job Hunter] You extracted the source code folder, which does not include the built JobHunter.exe yet.
echo Either:
echo   1. Download the compiled JobHunter-Windows-x64.zip release (no Python required), OR
echo   2. Install Python 3.11+ and Node.js, then double-click Build-Windows.bat to build JobHunter.exe.
echo.
pause
exit /b 2

:launch_python
powershell -NoProfile -WindowStyle Hidden -Command "try { $p = Start-Process -FilePath $env:JH_PY -ArgumentList '-m','jobhunter' -WorkingDirectory $env:JH_DIR -WindowStyle Hidden -PassThru; Start-Sleep -Milliseconds 900; if ($p.HasExited -and $p.ExitCode -ne 0) { exit $p.ExitCode } } catch { exit 1 }"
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
powershell -NoProfile -WindowStyle Hidden -Command "try { $p = Start-Process -FilePath 'py' -ArgumentList '-3','-m','jobhunter' -WorkingDirectory $env:JH_DIR -WindowStyle Hidden -PassThru; Start-Sleep -Milliseconds 900; if ($p.HasExited -and $p.ExitCode -ne 0) { exit $p.ExitCode } } catch { exit 1 }"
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
