@echo off
setlocal
cd /d "%~dp0"
"%~dp0..\..\runtime\venvs\collectors\Scripts\python.exe" collector.py --watch
if errorlevel 1 pause
