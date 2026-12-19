@echo off
REM NAJDA SMS board: info (log: _sms_link.log)
cd /d %~dp0
powershell -NoProfile -ExecutionPolicy Bypass -File tools\sms_link.ps1 -Phase info
timeout /t 8 >nul
