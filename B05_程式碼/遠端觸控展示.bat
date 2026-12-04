@echo off
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
set PY=python
where python >nul 2>nul || set PY=py
cd /d "%~dp0"
echo ============================================
echo   AI Fish 成果展 — 遠端觸控展示
echo   1. 啟動後端（已啟動則略過）
echo   2. 建立公開 https 網址與 QR Code
echo   3. 記得打開 Unity 按 Play
echo ============================================
curl -s -o nul http://localhost:5000/health && goto ready
start "AI Fish 後端" cmd /k "%PY% 2_backend\03_flask_backend.py"
echo 等待後端載入 YOLO 模型 ...
:wait
timeout /t 2 >nul
curl -s -o nul http://localhost:5000/health || goto wait
:ready
start "" "http://localhost:5000/"
%PY% 3_tools\remote_tunnel.py
pause
