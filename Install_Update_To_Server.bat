@echo off
chcp 65001 >nul
setlocal EnableExtensions EnableDelayedExpansion

echo ============================================================
echo   CorrespondenceSystem - Offline Server Update Installer
echo   Run this from USB/Flash Drive on the Offline Server!
echo   Works even while other users have the program open!
echo ============================================================
echo.

set "SRC=%~dp0"
if "%SRC:~-1%"=="\" set "SRC=%SRC:~0,-1%"
if not exist "%SRC%\CorrespondenceSystem.exe" (
    echo [ERROR] CorrespondenceSystem.exe was not found next to this script.
    pause
    exit /b 1
)

set "SAVED_FILE=%LOCALAPPDATA%\CorrespondenceSystem_server_path.txt"
set "SAVED_TARGET="
if exist "%SAVED_FILE%" (
    set /p "SAVED_TARGET="<"%SAVED_FILE%"
)

set "TARGET=%~1"
if "%TARGET%"=="" (
    if not "%SAVED_TARGET%"=="" (
        echo Saved Server Folder: %SAVED_TARGET%
        set /p "TARGET=Press ENTER to update this folder, or drag/paste a new folder path: "
        if "!TARGET!"=="" set "TARGET=%SAVED_TARGET%"
    ) else (
        set /p "TARGET=Drag & drop or type the Server Program Folder path ONCE: "
    )
)
rem Remove surrounding quotes if user dragged & dropped a folder
set "TARGET=%TARGET:"=%"
if "%TARGET:~-1%"=="\" set "TARGET=%TARGET:~0,-1%"

if "%TARGET%"=="" (
    echo [CANCELLED] No folder path provided.
    pause
    exit /b 1
)
if not exist "%TARGET%" (
    echo [ERROR] Folder does not exist: %TARGET%
    pause
    exit /b 1
)

> "%SAVED_FILE%" echo %TARGET%

for /f %%I in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd_HHmmss"') do set "VER=v%%I"
set "REL_DIR=%TARGET%\versions\%VER%"

echo.
echo [1/3] Installing release %VER% into: %REL_DIR%
echo       (Existing data\, logs\, and storage.json are NOT touched)
if not exist "%TARGET%\versions" mkdir "%TARGET%\versions"

robocopy "%SRC%" "%REL_DIR%" /E /XD data logs versions /XF storage.json Install_Update_To_Server.bat /R:2 /W:2 /NFL /NDL /NJH /NJS
if errorlevel 8 (
    echo [ERROR] Copy failed. Check permissions on %TARGET%.
    pause
    exit /b 1
)

echo [2/3] Updating launcher, icon, and shortcut helper in server root...
if exist "%SRC%\Start_Program.vbs" copy /Y "%SRC%\Start_Program.vbs" "%TARGET%\Start_Program.vbs" >nul
if exist "%SRC%\create_shortcut.bat" copy /Y "%SRC%\create_shortcut.bat" "%TARGET%\create_shortcut.bat" >nul
if exist "%SRC%\create_shortcut.ps1" copy /Y "%SRC%\create_shortcut.ps1" "%TARGET%\create_shortcut.ps1" >nul
if exist "%SRC%\app.ico" copy /Y "%SRC%\app.ico" "%TARGET%\app.ico" >nul

echo [3/3] Activating release %VER% in current_version.txt...
> "%TARGET%\current_version.txt" echo %VER%

echo.
echo ============================================================
echo   DONE! Release %VER% is now active on the server.
echo   - Online users keep working with zero interruption.
echo   - Next open from desktop icon uses %VER% automatically.
echo   - On any PC, run create_shortcut.bat ONCE to pin the icon.
echo ============================================================
echo.
pause
