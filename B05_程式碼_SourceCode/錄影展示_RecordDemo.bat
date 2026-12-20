@echo off
chcp 65001 >nul
REM 檔案 File：錄影展示_RecordDemo.bat
REM 中文：錄影用啟動：開後端與儀表板
REM English: Launcher for screen recording: backend and dashboard
REM 執行／位置 Usage：雙擊執行
set PYTHONIOENCODING=utf-8
set PY=python
where python >nul 2>nul || set PY=py
REM 優先使用已裝好套件的 Python 3.11，避免後來新裝的 Python 搶先／Prefer Python 3.11 that has the packages
py -3.11 -c "import flask" >nul 2>nul && set PY=py -3.11
cd /d "%~dp0"
echo 錄影用：開後端 + 儀表板自動輪播（每 60 秒一輪）
echo 記得到 Unity 按 Play
curl -s -o nul http://localhost:5000/health && goto ready
start "AI Fish 後端" cmd /c 2_後端_Backend\run_backend.bat
:wait
timeout /t 2 >nul
curl -s -o nul http://localhost:5000/health || goto wait
:ready
set CH=%ProgramFiles%\Google\Chrome\Application\chrome.exe
if exist "%CH%" (start "" "%CH%" --new-window --window-position=0,0 --window-size=1920,1032 --app=http://localhost:5000/#demo) else (start "" "http://localhost:5000/#demo")
