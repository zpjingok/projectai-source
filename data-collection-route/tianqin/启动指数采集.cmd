@echo off
cd /d "%~dp0"
"..\..\runtime\venvs\collectors\Scripts\python.exe" -X utf8 index_pipeline.py --collect --publish
set EXITCODE=%ERRORLEVEL%
echo.
echo 指数采集退出代码：%EXITCODE%
pause
exit /b %EXITCODE%
