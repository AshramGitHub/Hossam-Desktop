@echo off
cd /d "%~dp0"
echo ============================================
echo   Making the portable program folder
echo   Internet is needed on THIS computer only
echo   Please wait, it may take a few minutes...
echo ============================================

set "PYCMD="
py --version >nul 2>&1
if not errorlevel 1 set "PYCMD=py"

if not defined PYCMD (
  python --version >nul 2>&1
  if not errorlevel 1 set "PYCMD=python"
)

if not defined PYCMD (
  for /d %%D in ("%LOCALAPPDATA%\Microsoft\WindowsApps\PythonSoftwareFoundation.Python.3.*") do (
    if exist "%%D\python.exe" set "PYCMD=%%D\python.exe"
  )
)

if not defined PYCMD (
  echo Python was not found. Please install Python 3.11 or newer from python.org
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  "%PYCMD%" -m venv .venv
  if errorlevel 1 (
    echo Failed to prepare the program.
    pause
    exit /b 1
  )
)

fc /b "requirements.txt" ".venv\requirements.installed.txt" >nul 2>&1
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 (
    echo Failed to install packages. Check the internet connection and run again.
    pause
    exit /b 1
  )
  copy /y "requirements.txt" ".venv\requirements.installed.txt" >nul 2>&1
  echo ok> ".venv\ready.txt"
)

".venv\Scripts\python.exe" -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m pip install pyinstaller
  if errorlevel 1 (
    echo Failed to install the build tool. Check the internet connection.
    pause
    exit /b 1
  )
)

".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --noupx --windowed --name CorrespondenceSystem --collect-data tzdata --collect-all cryptography --hidden-import PySide6.QtPrintSupport --hidden-import app.crypto_utils --icon "app\resources\app.ico" --add-data "app\resources;app\resources" main.py
if errorlevel 1 (
  echo Build failed.
  pause
  exit /b 1
)

copy /y "Start_Program.vbs" "dist\CorrespondenceSystem\" >nul
if exist "app\resources\app.ico" copy /y "app\resources\app.ico" "dist\CorrespondenceSystem\app.ico" >nul
copy /y "create_shortcut.bat" "dist\CorrespondenceSystem\" >nul
copy /y "create_shortcut.ps1" "dist\CorrespondenceSystem\" >nul
copy /y "PORTABLE_README.txt" "dist\CorrespondenceSystem\" >nul
if exist "دليل_المستخدم.md" copy /y "دليل_المستخدم.md" "dist\CorrespondenceSystem\" >nul

echo.
echo ============================================
echo   BUILD DONE!
echo ============================================
set "DO_PUB="
set /p "DO_PUB=Publish this update to the Server now (works while users are online)? [Y/N, default=Y]: "
if /i "%DO_PUB%"=="" set "DO_PUB=Y"
if /i "%DO_PUB%"=="Y" (
  call "%~dp0publish_update.bat" "" --nopause
  pause
  exit /b 0
)

echo.
echo   A folder named CorrespondenceSystem will open now.
echo   Copy that whole folder to any computer, then run create_shortcut.bat ONCE.
explorer "dist\CorrespondenceSystem"
pause
