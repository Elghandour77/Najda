@echo off
REM NAJDA: start only the dashboard on :5173 (backend must already be running)
cd /d %~dp0dashboard
npx vite --host
