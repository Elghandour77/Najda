@echo off
REM NAJDA SMS board: serial (log: _sms_link.log)
cd /d %~dp0
powershell -NoProfile -ExecutionPolicy Bypass -File tools\sms_link.ps1 -Phase serial -Seconds 30
timeout /t 8 >nul
