@echo off
setlocal EnableExtensions

set "ROOT_DIR=%~dp0"
cd /d "%ROOT_DIR%"

echo [1/4] Building local web UI bundle...
if exist "package-lock.json" (
    call npm ci
) else (
    call npm install
)
if errorlevel 1 exit /b %errorlevel%
call npm run build
if errorlevel 1 exit /b %errorlevel%

if exist "%ROOT_DIR%web" rmdir /s /q "%ROOT_DIR%web"
xcopy /E /I /Y "%ROOT_DIR%dist" "%ROOT_DIR%web" >nul
if exist "%ROOT_DIR%jobhunter\web" rmdir /s /q "%ROOT_DIR%jobhunter\web"
xcopy /E /I /Y "%ROOT_DIR%dist" "%ROOT_DIR%jobhunter\web" >nul

echo [2/4] Setting up Python 3.11+ build environment...
if not exist ".venv-win" (
    py -3.11 -m venv .venv-win
    if errorlevel 1 (
        python -m venv .venv-win
        if errorlevel 1 exit /b %errorlevel%
    )
)
call ".venv-win\Scripts\activate.bat"
python -m pip install --upgrade pip
pip install -r requirements-windows.txt
if errorlevel 1 exit /b %errorlevel%

echo [3/4] Running automated test suite...
python -m unittest discover -s tests -v
if errorlevel 1 exit /b %errorlevel%

echo [4/4] Packaging JobHunter-Windows-x64.zip...
if exist "dist_win" rmdir /s /q "dist_win"
if exist "build_win" rmdir /s /q "build_win"
pyinstaller --noconfirm --distpath dist_win --workpath build_win JobHunter.spec
if errorlevel 1 exit /b %errorlevel%

if exist "release_stage" rmdir /s /q "release_stage"
mkdir "release_stage\JobHunter-Windows-x64"
xcopy /E /I /Y "dist_win\JobHunter" "release_stage\JobHunter-Windows-x64\JobHunter" >nul
copy /Y "Start.bat" "release_stage\JobHunter-Windows-x64\Start.bat" >nul
copy /Y "README-Windows.txt" "release_stage\JobHunter-Windows-x64\README-Windows.txt" >nul

if exist "JobHunter-Windows-x64.zip" del /f /q "JobHunter-Windows-x64.zip"
powershell -NoProfile -Command "Compress-Archive -Path 'release_stage\JobHunter-Windows-x64' -DestinationPath 'JobHunter-Windows-x64.zip' -Force"
if errorlevel 1 exit /b %errorlevel%

echo Build complete: "%ROOT_DIR%JobHunter-Windows-x64.zip"
exit /b 0
