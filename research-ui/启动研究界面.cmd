@echo off
set "SCRIPT=%~dp0scripts\start-server.ps1"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT%"
if errorlevel 1 pause
