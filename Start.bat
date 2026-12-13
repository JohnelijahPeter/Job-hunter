@echo off
setlocal EnableExtensions

set "BASE_DIR=%~dp0"
set "EXE_PATH=%BASE_DIR%JobHunter\JobHunter.exe"
set "LOG_FILE=%LOCALAPPDATA%\JobHunter\logs\startup.log"

if not exist "%EXE_PATH%" (
    echo.
    echo [Job Hunter] Could not find "%EXE_PATH%".
    echo Please extract the complete JobHunter-Windows-x64.zip archive before running Start.bat.
    echo.
    pause
    exit /b 2
)

if not exist "%LOCALAPPDATA%\JobHunter\logs" (
    mkdir "%LOCALAPPDATA%\JobHunter\logs" >nul 2>&1
)

rem Launch detached so no terminal window stays open while Job Hunter runs in the tray
powershell -NoProfile -WindowStyle Hidden -Command "try { $p = Start-Process -FilePath '%EXE_PATH%' -WorkingDirectory '%BASE_DIR%JobHunter' -PassThru; Start-Sleep -Milliseconds 900; if ($p.HasExited -and $p.ExitCode -ne 0) { exit $p.ExitCode } } catch { exit 1 }"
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
