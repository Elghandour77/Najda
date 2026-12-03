@echo off
REM Screen-records the web demo on the satellite map. Log: webdemo.log  Output: video\out\web_demo\
cd /d %~dp0
set PY=
where python >nul 2>nul && set PY=python
if "%PY%"=="" where py >nul 2>nul && set PY=py -3
set PYTHONIOENCODING=utf-8
echo ===== web demo recording %date% %time% ===== > webdemo.log
%PY% -u video\record_web_demo.py >> webdemo.log 2>&1
echo ===== ALL DONE ===== >> webdemo.log
exit
