@echo off
chcp 65001 >nul
REM 檔案 File：啟動系統_StartSystem.bat
REM 中文：一鍵啟動：開後端（自動重啟）並打開儀表板，顯示本機 IPv4 給監測站設定
REM English: One-click start: launches the backend (auto-restart) and opens the dashboard; shows the PC IPv4 for the station
REM 執行／位置 Usage：雙擊執行，再到 Unity 按 Play
set PYTHONIOENCODING=utf-8
set PY=python
where python >nul 2>nul || set PY=py
REM 優先使用已裝好套件的 Python 3.11，避免後來新裝的 Python 搶先／Prefer Python 3.11 that has the packages
py -3.11 -c "import flask" >nul 2>nul && set PY=py -3.11
cd /d "%~dp0"
echo ============================================
echo   AI Fish 魚隻體型估測系統 — 啟動
echo   1. 後端 http://localhost:5000（新視窗，請勿關閉；意外停止會自動重新啟動）
echo   2. 後端就緒後自動開啟儀表板
echo   3. 打開 Unity「UnderWater project」按 Play → 虛擬端即時數據
echo ============================================
curl -s -o nul http://localhost:5000/health && goto ready
start "AI Fish 後端" cmd /c 2_後端_Backend\run_backend.bat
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
