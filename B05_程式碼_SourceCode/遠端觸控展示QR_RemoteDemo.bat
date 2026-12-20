@echo off
chcp 65001 >nul
REM 檔案 File：遠端觸控展示_RemoteDemo.bat
REM 中文：成果展遠端觸控：開後端並以 Cloudflare Tunnel 產生公開網址與 QR Code
REM English: Exhibition remote touch: starts the backend and creates a public URL + QR code via Cloudflare Tunnel
REM 執行／位置 Usage：雙擊執行
set PYTHONIOENCODING=utf-8
set PY=python
where python >nul 2>nul || set PY=py
REM 優先使用已裝好套件的 Python 3.11，避免後來新裝的 Python 搶先／Prefer Python 3.11 that has the packages
py -3.11 -c "import flask" >nul 2>nul && set PY=py -3.11
cd /d "%~dp0"
echo ============================================
echo   AI Fish 成果展 — 遠端觸控展示
echo   1. 啟動後端（已啟動則略過）
echo   2. 建立公開 https 網址與 QR Code
echo   3. 記得打開 Unity 按 Play
echo ============================================
curl -s -o nul http://localhost:5000/health && goto ready
start "AI Fish 後端" cmd /c 2_後端_Backend\run_backend.bat
echo 等待後端載入 YOLO 模型 ...
:wait
timeout /t 2 >nul
curl -s -o nul http://localhost:5000/health || goto wait
:ready
start "" "http://localhost:5000/"
%PY% 3_工具程式_Tools\remote_tunnel.py
pause
