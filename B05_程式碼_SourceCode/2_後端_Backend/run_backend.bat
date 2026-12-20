@echo off
chcp 65001 >nul
REM 檔案 File：run_backend.bat
REM 中文：後端守護啟動：啟動後端，後端意外停止時 3 秒內自動重新啟動
REM English: Backend watchdog launcher: starts the backend and restarts it within 3 s if it stops
REM 執行／位置 Usage：由 啟動系統_StartSystem.bat 自動呼叫
set PYTHONIOENCODING=utf-8
set PY=python
where python >nul 2>nul || set PY=py
REM 優先使用已裝好套件的 Python 3.11，避免後來新裝的 Python 搶先／Prefer Python 3.11 that has the packages
py -3.11 -c "import flask" >nul 2>nul && set PY=py -3.11
cd /d "%~dp0\.."
title AI Fish 後端（自動重啟，請勿關閉）
echo ============================================
echo   AI Fish 後端 http://localhost:5000
echo   後端若意外停止，3 秒後自動重新啟動（Unity 會自動重連）
echo   要結束後端：直接關掉這個視窗
echo ============================================
:loop
curl -s -o nul -m 3 http://localhost:5000/health && (
  echo 已有後端在執行，不重複啟動；10 秒後再檢查
  timeout /t 10 /nobreak >nul
  goto loop
)
echo [%date% %time%] 啟動後端 ...
%PY% 2_後端_Backend\03_flask_backend.py
echo.
echo [%date% %time%] 後端已停止（代碼 %errorlevel%），3 秒後自動重新啟動 ...
timeout /t 3 /nobreak >nul
goto loop
