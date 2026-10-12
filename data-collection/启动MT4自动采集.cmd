@echo off
setlocal
cd /d "%~dp0.."
"runtime\venvs\collectors\Scripts\python.exe" data-collection\run.py --mt4-watch
pause
