@echo off
REM NAJDA-RF: the laptop as the in-car unit. Keep this window open; Ctrl+C to stop.
cd /d %~dp0
set PY=
where python >nul 2>nul && set PY=python
if "%PY%"=="" where py >nul 2>nul && set PY=py -3
set PYTHONIOENCODING=utf-8
echo Installing bleak (first time only)...
%PY% -m pip install -q bleak websockets pillow arabic-reshaper python-bidi
%PY% rf\tools\laptop_car_unit.py --debug
pause
