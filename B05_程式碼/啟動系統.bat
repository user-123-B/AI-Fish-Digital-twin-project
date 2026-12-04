@echo off
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
set PY=python
where python >nul 2>nul || set PY=py
cd /d "%~dp0"
echo ============================================
echo   AI Fish 魚隻體型估測系統 — 啟動
echo   1. 後端 http://localhost:5000（新視窗，請勿關閉）
echo   2. 後端就緒後自動開啟儀表板
echo   3. 打開 Unity「UnderWater project」按 Play → 虛擬端即時數據
echo ============================================
curl -s -o nul http://localhost:5000/health && goto ready
start "AI Fish 後端" cmd /k "%PY% 2_backend\03_flask_backend.py"
echo 等待後端載入 YOLO 模型 ...
:wait
timeout /t 2 >nul
curl -s -o nul http://localhost:5000/health || goto wait
:ready
start "" "http://localhost:5000/"
echo.
echo 現場監測站（樹莓派）的「專題後端網址」請填 http://本機IPv4:5000，本機 IPv4：
ipconfig | findstr /c:"IPv4"
echo.
pause
