@echo off
REM NAJDA SMS board: flash (log: _sms_link.log)
cd /d %~dp0
powershell -NoProfile -ExecutionPolicy Bypass -File tools\sms_link.ps1 -Phase flash
timeout /t 8 >nul
