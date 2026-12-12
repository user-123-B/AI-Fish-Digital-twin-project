@echo off
chcp 65001 >nul
REM 檔案 File：07_K8s移除_Delete.bat
REM 中文：移除 Kubernetes 上的 AI Fish（含持久磁碟裡的資料，下次部署會重新放入預設資料）
REM English: Remove AI Fish from Kubernetes (including its volume)
REM 執行／位置 Usage：雙擊執行
setlocal
cd /d "%~dp0\.."
if not exist "%~dp0logs" mkdir "%~dp0logs"
set C=10_容器部署_Container
set IMG=bobbq/aifish-backend:1.0

kubectl delete namespace aifish
echo [完成] 已移除 Kubernetes 上的 AI Fish
pause
