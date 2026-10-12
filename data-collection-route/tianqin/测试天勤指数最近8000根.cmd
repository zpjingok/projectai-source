@echo off
cd /d "%~dp0"
..\..\runtime\venvs\collectors\Scripts\python.exe -X utf8 tq_index_recent_probe.py
pause
