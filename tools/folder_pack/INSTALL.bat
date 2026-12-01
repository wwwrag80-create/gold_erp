@echo off
title Install Jadeite Gold ERP (folder version)
cd /d "%~dp0"
echo.
echo  ==========================================
echo     INSTALL JADEITE GOLD ERP - FOLDER VERSION
echo  ==========================================
echo.
set "SRC=%~dp0gold_erp"
if not exist "%SRC%\gold_erp.exe" (
    echo  [ERROR] Keep this file next to the "gold_erp" folder
    echo          ^(extract the whole zip first^), then run it again.
    pause
    exit /b 1
)

tasklist /fi "imagename eq gold_erp.exe" 2>nul | find /i "gold_erp.exe" >nul
if not errorlevel 1 (
    echo  [!] Jadeite is open. Close it ^(all windows^), then run this again.
    pause
    exit /b 1
)

rem The program goes next to the data folder - the data itself is NOT touched
set "DEST=%LOCALAPPDATA%\JadeiteERP\Program"
if exist "D:\TreeSoft_System\" set "DEST=D:\TreeSoft_System\Program"
set "JDEST=%DEST%"

echo  [1/3] Copying the program to: %DEST%
robocopy "%SRC%" "%DEST%" /E /R:2 /W:2 /NFL /NDL /NJH /NJS /NP >nul
if errorlevel 8 (
    echo  [ERROR] Copy failed. Close Jadeite and any antivirus scan, then retry.
    pause
    exit /b 1
)

echo  [2/3] Allowing the files and creating the desktop shortcut...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-ChildItem -LiteralPath $env:JDEST -Recurse -File | Unblock-File -ErrorAction SilentlyContinue; $d=[Environment]::GetFolderPath('Desktop'); $s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'Jadeite Gold ERP.lnk')); $s.TargetPath=(Join-Path $env:JDEST 'gold_erp.exe'); $s.WorkingDirectory=$env:JDEST; $s.IconLocation=(Join-Path $env:JDEST 'gold_erp.exe')+',0'; $s.Save()"

echo  [3/3] Starting Jadeite...
start "" "%DEST%\gold_erp.exe"
echo.
echo  ==========================================
echo   DONE. From now on open Jadeite from the
echo   "Jadeite Gold ERP" shortcut on the desktop.
echo   Your data was not moved or changed.
echo  ==========================================
echo.
pause
