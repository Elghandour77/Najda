@echo off
REM Step 1 of the demo: install the backend, check the AI model key, download the real roads. Log: setup.log
cd /d %~dp0
set PY=
where python >nul 2>nul && set PY=python
if "%PY%"=="" where py >nul 2>nul && set PY=py -3
if "%PY%"=="" (echo Python not found. & pause & exit /b 1)
echo ===== setup started %date% %time% ===== > setup.log
%PY% -u -m pip install --default-timeout=120 --retries 10 -r backend\requirements.txt playwright >> setup.log 2>&1
echo ===== pip done ===== >> setup.log
%PY% -u backend\scripts\check_llm.py >> setup.log 2>&1
echo ===== llm check done ===== >> setup.log
%PY% -u backend\scripts\fetch_osm.py >> setup.log 2>&1
echo ===== ALL DONE ===== >> setup.log
type setup.log
pause
