@echo off
title Build Jadeite (folder)
color 0B
cd /d "%~dp0"
echo.
echo  ==========================================
echo     BUILD JADEITE - FOLDER VERSION
echo     (fast start: nothing is unpacked on each run)
echo  ==========================================
echo.

python --version >nul 2>&1
if errorlevel 1 (
    echo  [ERROR] Python is not installed.
    pause
    exit /b 1
)

echo  [1/4] Removing old build...
if exist "dist\gold_erp" rmdir /s /q "dist\gold_erp"
if exist "build" rmdir /s /q "build"
for %%f in (*.spec) do del /f /q "%%f"
echo         OK
echo.

echo  [2/4] Installing tools...
python -m pip install --upgrade pip
python -m pip install --no-deps "PyQt5==5.15.13" "PyQt5-Qt5==5.15.2" "PyQt5-sip==12.20.2" "PyQtWebEngine==5.15.8" "PyQtWebEngine-Qt5==5.15.2" "PyQt-Fluent-Widgets==1.11.3" "PyQt5-Frameless-Window==0.8.2" darkdetect pywin32
python -m pip install qrcode pillow python-barcode pyinstaller
echo.

echo  [3/4] Checking PyInstaller...
python -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
    echo  [ERROR] PyInstaller not installed.
    echo          Run:  python -m pip install pyinstaller
    pause
    exit /b 1
)
echo         OK
echo.

echo  [4/4] Building... wait 3-10 minutes
echo.
python core\build.py --clean
if errorlevel 1 (
    echo.
    echo  [ERROR] Build failed. Read the message above.
    pause
    exit /b 1
)

if not exist "dist\gold_erp\gold_erp.exe" (
    echo  [ERROR] dist\gold_erp\gold_erp.exe was not created.
    pause
    exit /b 1
)
copy /y "tools\folder_pack\INSTALL.bat" "dist\INSTALL.bat" >nul

echo.
echo  ==========================================
echo   SUCCESS
echo   Folder:  dist\gold_erp\   (program = gold_erp.exe inside it)
echo.
echo   To install on this PC: run  dist\INSTALL.bat
echo   It copies the folder to D:\TreeSoft_System\Program
echo   and puts a "Jadeite Gold ERP" shortcut on the desktop.
echo   Your data stays where it is (D:\TreeSoft_System\Data).
echo.
echo   Copy the WHOLE folder, never gold_erp.exe alone.
echo  ==========================================
explorer dist
echo.
pause
