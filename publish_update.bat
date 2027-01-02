@echo off
chcp 65001 >nul
setlocal EnableExtensions EnableDelayedExpansion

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

set "SAVED_FILE=%~dp0.server_target.txt"
set "SAVED_TARGET="
if exist "%SAVED_FILE%" (
    set /p "SAVED_TARGET="<"%SAVED_FILE%"
)

set "TARGET=%~1"
if "%TARGET%"=="" (
    if not "%SAVED_TARGET%"=="" (
        echo Saved Server Folder: %SAVED_TARGET%
        set /p "TARGET=Press ENTER to use saved folder, or type a new path: "
        if "!TARGET!"=="" set "TARGET=%SAVED_TARGET%"
    ) else (
        set /p "TARGET=Enter Server Program Folder path ONCE (e.g. \\SERVER\Share\CorrespondenceSystem): "
    )
)
if "%TARGET%"=="" (
    if not "%SAVED_TARGET%"=="" (
        set "TARGET=%SAVED_TARGET%"
    ) else (
        echo [CANCELLED] No target folder provided.
        pause
        exit /b 1
    )
)
if "%TARGET:~-1%"=="\" set "TARGET=%TARGET:~0,-1%"

if not exist "%TARGET%" (
    echo [ERROR] Target folder does not exist or is unreachable: %TARGET%
    pause
    exit /b 1
)

> "%SAVED_FILE%" echo %TARGET%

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

echo [2/3] Updating launcher, icon, and shortcut helper on server...
if exist "%~dp0Start_Program.vbs" copy /Y "%~dp0Start_Program.vbs" "%TARGET%\Start_Program.vbs" >nul
if exist "%~dp0create_shortcut.bat" copy /Y "%~dp0create_shortcut.bat" "%TARGET%\create_shortcut.bat" >nul
if exist "%~dp0create_shortcut.ps1" copy /Y "%~dp0create_shortcut.ps1" "%TARGET%\create_shortcut.ps1" >nul
if exist "%~dp0app\resources\app.ico" copy /Y "%~dp0app\resources\app.ico" "%TARGET%\app.ico" >nul

echo [3/3] Activating release %VER% in current_version.txt...
> "%TARGET%\current_version.txt" echo %VER%

echo.
echo ============================================================
echo   SUCCESS! Release %VER% is now live on the server.
echo   - Online users can continue working without interruption.
echo   - Anyone opening the desktop shortcut now gets %VER% instantly.
echo   - Run create_shortcut.bat ONCE on any new PC to create the icon.
echo ============================================================
echo.
if /i not "%~2"=="--nopause" pause
