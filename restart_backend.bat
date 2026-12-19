@echo off
REM NAJDA: restart only the backend on :8000 (dashboard keeps running)
cd /d %~dp0
powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }"
timeout /t 2 >nul
if exist backend\data\real_road.graphml if "%NAJDA_GRAPH_PATH%"=="" set NAJDA_GRAPH_PATH=%~dp0backend\data\real_road.graphml
start "NAJDA backend" cmd /k "cd backend && python -m uvicorn najda.server:app --host 0.0.0.0 --port 8000"
