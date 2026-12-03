@echo off
REM Records one real run (real model) for the web demo. Log: replay.log  Output: dashboard\public\replay.json
cd /d %~dp0
set PY=
where python >nul 2>nul && set PY=python
if "%PY%"=="" where py >nul 2>nul && set PY=py -3
set NAJDA_GRAPH_PATH=%~dp0backend\data\real_road.graphml
set PYTHONIOENCODING=utf-8
echo ===== replay recording %date% %time% ===== > replay.log
%PY% -m pip install -q websockets >> replay.log 2>&1
start "najda-server" /min cmd /c "cd /d %~dp0backend && %PY% -m uvicorn najda.server:app --port 8000 > %~dp0server.log 2>&1"
timeout /t 12 /nobreak >nul
%PY% -u video\record_replay.py >> replay.log 2>&1
echo ===== ALL DONE ===== >> replay.log
taskkill /fi "WINDOWTITLE eq najda-server*" /t /f >nul 2>nul
exit
