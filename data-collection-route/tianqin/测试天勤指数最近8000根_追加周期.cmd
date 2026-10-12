@echo off
cd /d "%~dp0"
..\..\runtime\venvs\collectors\Scripts\python.exe -X utf8 tq_index_recent_probe.py --periods 15m,30m,2h,4h
pause
