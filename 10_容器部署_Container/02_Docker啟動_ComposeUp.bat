@echo off
chcp 65001 >nul
REM 檔案 File：02_Docker啟動_ComposeUp.bat
REM 中文：用 Docker Compose 啟動後端＋儀表板，成功後自動開啟 http://localhost:5000
REM English: Start backend + dashboard with Docker Compose
REM 執行／位置 Usage：雙擊執行；要先關掉一般版後端（啟動系統的後端視窗）
setlocal
cd /d "%~dp0\.."
if not exist "%~dp0logs" mkdir "%~dp0logs"
set C=10_容器部署_Container
set IMG=bobbq/aifish-backend:1.0

curl -s -o nul -m 3 http://localhost:5000/health && (
  docker ps --filter name=aifish-backend --format "{{.Names}}" | findstr aifish-backend >nul || (
    echo [注意] localhost:5000 已經有後端在跑（一般版或 Kubernetes 版），請先關掉再執行。
    pause
    exit /b 1
  )
)
docker compose -f %C%\docker-compose.yml up -d
if errorlevel 1 ( echo [失敗] 啟動失敗 & pause & exit /b 1 )
echo 等待後端載入模型（約 30～60 秒）...
for /l %%i in (1,1,60) do (
  curl -s -o nul -m 3 http://localhost:5000/health && goto ok
  timeout /t 3 /nobreak >nul
)
echo [失敗] 3 分鐘內沒有啟動完成，記錄如下：
docker logs --tail 30 aifish-backend
pause
exit /b 1
:ok
echo [完成] 後端已在容器中執行：http://localhost:5000
docker ps --filter name=aifish-backend
start "" http://localhost:5000
pause
