@echo off
REM NAJDA-RF: open the dashboard from this folder (no internet needed). Keep this window open.
cd /d %~dp0
set PY=
where python >nul 2>nul && set PY=python
if "%PY%"=="" where py >nul 2>nul && set PY=py -3
start "" http://127.0.0.1:8765/dashboard/
%PY% -m http.server 8765 --bind 127.0.0.1 -d rf\web
pause
