@echo off
chcp 65001 >nul
REM 檔案 File：03_Docker停止_ComposeDown.bat
REM 中文：停止 Docker Compose 版後端（資料保留在磁碟區，下次啟動還在）
REM English: Stop the Docker Compose backend (data kept)
REM 執行／位置 Usage：雙擊執行
setlocal
cd /d "%~dp0\.."
if not exist "%~dp0logs" mkdir "%~dp0logs"
set C=10_容器部署_Container
set IMG=bobbq/aifish-backend:1.0

docker compose -f %C%\docker-compose.yml down
echo [完成] 已停止容器版後端（資料保留）
pause
