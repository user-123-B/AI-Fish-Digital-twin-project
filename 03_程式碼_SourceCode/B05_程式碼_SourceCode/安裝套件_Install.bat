@echo off
chcp 65001 >nul
REM 檔案 File：安裝套件_Install.bat
REM 中文：安裝 Python 套件（requirements.txt）
REM English: Installs the Python packages listed in requirements.txt
REM 執行／位置 Usage：第一次使用前雙擊一次
set PYTHONIOENCODING=utf-8
set PY=python
where python >nul 2>nul || set PY=py

cd /d "%~dp0"
%PY% -m pip install -r requirements.txt
pause
