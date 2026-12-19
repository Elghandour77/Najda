@echo off
REM NAJDA: install arduino-cli + ESP32 core for flashing (log: _sms_link.log)
cd /d %~dp0
powershell -NoProfile -ExecutionPolicy Bypass -File tools\sms_link.ps1 -Phase install
timeout /t 8 >nul
