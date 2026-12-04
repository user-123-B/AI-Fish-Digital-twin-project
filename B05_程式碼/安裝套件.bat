@echo off
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
set PY=python
where python >nul 2>nul || set PY=py

cd /d "%~dp0"
%PY% -m pip install -r requirements.txt
pause
