@echo off
chcp 65001 >nul
setlocal EnableExtensions

echo ============================================================
echo   CorrespondenceSystem - Zero-Downtime Server Update Publisher
echo   Publishes dist\CorrespondenceSystem to Server even while
echo   other users have the program open!
echo ============================================================
echo.

set "SRC=%~dp0dist\CorrespondenceSystem"
if not exist "%SRC%\CorrespondenceSystem.exe" (
    echo [ERROR] Build not found at: %SRC%\CorrespondenceSystem.exe
    echo         Please run build_exe.bat first!
    pause
    exit /b 1
)

set "TARGET=%~1"
if "%TARGET%"=="" (
    set /p "TARGET=Enter Server Program Folder path (e.g. \\SERVER\Share\CorrespondenceSystem): "
)
if "%TARGET%"=="" (
    echo [CANCELLED] No target folder provided.
    pause
    exit /b 1
)
if "%TARGET:~-1%"=="\" set "TARGET=%TARGET:~0,-1%"

if not exist "%TARGET%" (
    echo [ERROR] Target folder does not exist or is unreachable: %TARGET%
    pause
    exit /b 1
)

for /f %%I in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd_HHmmss"') do set "VER=v%%I"
set "REL_DIR=%TARGET%\versions\%VER%"

echo.
echo [1/3] Copying new release to: %REL_DIR%
echo       (data\, logs\, and storage.json on the server are NOT touched)
if not exist "%TARGET%\versions" mkdir "%TARGET%\versions"

robocopy "%SRC%" "%REL_DIR%" /E /XD data logs /XF storage.json /R:2 /W:2 /NFL /NDL /NJH /NJS
if errorlevel 8 (
    echo [ERROR] Failed to copy files to server. Check write permissions on %TARGET%.
    pause
    exit /b 1
)

echo [2/3] Ensuring Start_Program.vbs launcher is up to date...
if exist "%~dp0Start_Program.vbs" (
    copy /Y "%~dp0Start_Program.vbs" "%TARGET%\Start_Program.vbs" >nul
)

echo [3/3] Activating release %VER% in current_version.txt...
> "%TARGET%\current_version.txt" echo %VER%

echo.
echo ============================================================
echo   SUCCESS! Release %VER% is now live on the server.
echo   - Online users can continue working without interruption.
echo   - Anyone opening Start_Program.vbs now gets %VER% instantly.
echo   - Old folders in versions\ can be deleted later when idle.
echo ============================================================
echo.
pause
