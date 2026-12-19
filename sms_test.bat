@echo off
REM NAJDA SMS board: test (log: _sms_link.log)
cd /d %~dp0
powershell -NoProfile -ExecutionPolicy Bypass -File tools\sms_link.ps1 -Phase test -Seconds 100
timeout /t 8 >nul
