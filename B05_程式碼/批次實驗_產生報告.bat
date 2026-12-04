@echo off
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
set PY=python
where python >nul 2>nul || set PY=py
cd /d "%~dp0"
%PY% 3_tools\19_batch_report.py %*
if exist 8_實驗結果 start "" "8_實驗結果"
pause
