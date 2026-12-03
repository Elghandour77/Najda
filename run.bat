@echo off
REM One command on Windows: backend on :8000 + dashboard on :5173
cd /d %~dp0
if exist backend\data\real_road.graphml if "%NAJDA_GRAPH_PATH%"=="" set NAJDA_GRAPH_PATH=%~dp0backend\data\real_road.graphml
python -m pip install -q -r backend\requirements.txt
if not exist dashboard\node_modules (cd dashboard && call npm install && cd ..)
start "NAJDA backend" cmd /k "cd backend && python -m uvicorn najda.server:app --host 0.0.0.0 --port 8000"
timeout /t 3 >nul
echo Dashboard: http://localhost:5173
echo Phones: http://YOUR-LAPTOP-IP:8000/driver   (ipconfig shows the IP)
cd dashboard && npx vite --host
