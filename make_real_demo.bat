@echo off
REM Real demo video in one double-click: real Cairo roads + satellite + real AI detection.
REM Put your fire video in the "media" folder first (any .mp4).
cd /d %~dp0
python tools_make_real_demo.py %*
pause
