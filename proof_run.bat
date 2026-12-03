@echo off
REM Proof run with the real model: screenshots + log in video\out\proof. Log: proof.log
cd /d %~dp0
set PY=
where python >nul 2>nul && set PY=python
if "%PY%"=="" where py >nul 2>nul && set PY=py -3
set NAJDA_GRAPH_PATH=%~dp0backend\data\real_road.graphml
set PYTHONIOENCODING=utf-8
echo ===== proof started %date% %time% ===== > proof.log
start "najda-server" /min cmd /c "cd /d %~dp0backend && %PY% -m uvicorn najda.server:app --port 8000 > %~dp0server.log 2>&1"
timeout /t 10 /nobreak >nul
%PY% -u video\proof_shots.py >> proof.log 2>&1
echo ===== ALL DONE ===== >> proof.log
taskkill /fi "WINDOWTITLE eq najda-server*" /t /f >nul 2>nul
exit
