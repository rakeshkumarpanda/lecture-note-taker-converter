@echo off
rem Double-click this file on Windows to build the installer.
cd /d "%~dp0.."
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build-installer.ps1
echo.
pause
