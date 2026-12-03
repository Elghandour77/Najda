@echo off
REM End-to-end check with the real model. Log: check.log
cd /d %~dp0
set PY=
where python >nul 2>nul && set PY=python
if "%PY%"=="" where py >nul 2>nul && set PY=py -3
set NAJDA_GRAPH_PATH=%~dp0backend\data\real_road.graphml
set PYTHONIOENCODING=utf-8
echo ===== check started %date% %time% ===== > check.log
start "najda-server" /min cmd /c "cd /d %~dp0backend && %PY% -m uvicorn najda.server:app --port 8000 > %~dp0server.log 2>&1"
timeout /t 10 /nobreak >nul
%PY% -u video\proof_shots.py >> check.log 2>&1
%PY% -u video\full_check.py >> check.log 2>&1
echo ===== ALL DONE ===== >> check.log
taskkill /fi "WINDOWTITLE eq najda-server*" /t /f >nul 2>nul
exit
