@echo off
chcp 65001 >nul
REM 檔案 File：模擬展示_SimDemo.bat
REM 中文：沒有 Unity 時的展示：啟動後端與模擬資料餵送器
REM English: Demo without Unity: starts the backend and the mock data feeder
REM 執行／位置 Usage：雙擊執行
set PYTHONIOENCODING=utf-8
set PY=python
where python >nul 2>nul || set PY=py
cd /d "%~dp0"
echo 沒開 Unity 時用：後端 + 模擬餵送器（虛擬魚群畫面、體型數據）+ 儀表板
echo 開 Unity 按 Play 前，請先關掉「AI Fish 模擬餵送器」視窗，避免兩份數據混在一起
curl -s -o nul http://localhost:5000/health && goto ready
start "AI Fish 後端" cmd /c 2_後端_Backend\run_backend.bat
:wait
timeout /t 2 >nul
curl -s -o nul http://localhost:5000/health || goto wait
:ready
start "AI Fish 模擬餵送器" cmd /k "%PY% 2_後端_Backend\12_mock_feeder.py"
start "" "http://localhost:5000/"
