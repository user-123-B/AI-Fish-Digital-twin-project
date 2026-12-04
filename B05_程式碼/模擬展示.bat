@echo off
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
set PY=python
where python >nul 2>nul || set PY=py
cd /d "%~dp0"
echo 沒開 Unity 時用：後端 + 模擬餵送器（虛擬魚群畫面、體型數據）+ 儀表板
echo 開 Unity 按 Play 前，請先關掉「AI Fish 模擬餵送器」視窗，避免兩份數據混在一起
curl -s -o nul http://localhost:5000/health && goto ready
start "AI Fish 後端" cmd /k "%PY% 2_backend\03_flask_backend.py"
:wait
timeout /t 2 >nul
curl -s -o nul http://localhost:5000/health || goto wait
:ready
start "AI Fish 模擬餵送器" cmd /k "%PY% 2_backend\12_mock_feeder.py"
start "" "http://localhost:5000/"
