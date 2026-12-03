@echo off
REM Step 2: run NAJDA on the real Ring Road (Warraq) and record one clip per scene. Logs: server.log, record.log
cd /d %~dp0
set PY=
where python >nul 2>nul && set PY=python
if "%PY%"=="" where py >nul 2>nul && set PY=py -3
set NAJDA_GRAPH_PATH=%~dp0backend\data\real_road.graphml
set PYTHONIOENCODING=utf-8
echo ===== record started %date% %time% ===== > record.log
%PY% -m playwright install ffmpeg >> record.log 2>&1
start "najda-server" /min cmd /c "cd /d %~dp0backend && %PY% -m uvicorn najda.server:app --port 8000 > %~dp0server.log 2>&1"
timeout /t 10 /nobreak >nul
%PY% -u video\record_agents.py %* >> record.log 2>&1
echo ===== ALL DONE ===== >> record.log
taskkill /fi "WINDOWTITLE eq najda-server*" /t /f >nul 2>nul
type record.log
pause
