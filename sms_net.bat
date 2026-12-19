@echo off
REM NAJDA: who is on the hotspot (log: _sms_net.log)
cd /d %~dp0
powershell -NoProfile -ExecutionPolicy Bypass -File tools\sms_link.ps1 -Phase net
timeout /t 5 >nul
