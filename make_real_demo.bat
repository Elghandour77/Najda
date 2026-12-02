@echo off
REM Real demo video in one double-click: real Cairo roads + satellite imagery + real AI detection on real fire footage.
cd /d %~dp0
set PY=
where python >nul 2>nul && set PY=python
if "%PY%"=="" where py >nul 2>nul && set PY=py -3
if "%PY%"=="" if exist "%USERPROFILE%\anaconda3\python.exe" set PY="%USERPROFILE%\anaconda3\python.exe"
if "%PY%"=="" (echo Python not found. Install Python 3.11 from python.org & pause & exit /b 1)
%PY% -u tools_make_real_demo.py %* > make_real_demo.log 2>&1
type make_real_demo.log
echo.
echo ===== finished (log: make_real_demo.log) =====
pause
