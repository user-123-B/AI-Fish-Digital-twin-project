@echo off
chcp 65001 >nul
REM File: 05_K8s部署_Deploy.bat
REM 中文：部署到 Docker Desktop 內建 Kubernetes（命名空間、設定、PVC、部署、服務）
REM English: Deploy the backend to Docker Desktop Kubernetes
REM Usage：雙擊執行；會先停掉 Compose 版（都用 5000 埠），過程記錄在 logs\deploy.log
setlocal
cd /d "%~dp0\.."
if not exist "%~dp0logs" mkdir "%~dp0logs"
set C=10_容器部署_Container
set IMG=bobbq/aifish-backend:1.0
set LOG=%~dp0logs\deploy.log
echo 部署中（約 3～8 分鐘），過程記錄：%LOG%
(
echo ===== %date% %time% =====
kubectl config use-context docker-desktop
kubectl get nodes
docker compose -f %C%\docker-compose.yml down
docker inspect desktop-control-plane >nul 2>&1
if not errorlevel 1 (
  echo [載入映像到 kind 節點，免從 Docker Hub 下載]
  docker save --platform linux/amd64 -o "%TEMP%\aifish-image.tar" %IMG%
  docker cp "%TEMP%\aifish-image.tar" desktop-control-plane:/aifish-image.tar
  docker exec desktop-control-plane ctr -n k8s.io images import --platform linux/amd64 /aifish-image.tar
  docker exec desktop-control-plane rm -f /aifish-image.tar
  del "%TEMP%\aifish-image.tar"
)
kubectl apply -f %C%\k8s
echo [等待 Pod 就緒]
kubectl -n aifish rollout status deploy/aifish-backend --timeout=600s
kubectl -n aifish get deploy,pod,svc,pvc
) > "%LOG%" 2>&1
type "%LOG%"
for /l %%i in (1,1,40) do (
  curl -s -o nul -m 3 http://localhost:5000/health && goto ok
  timeout /t 3 /nobreak >nul
)
echo [注意] Pod 已啟動，但 localhost:5000 還連不到；請確認一般版後端已關閉。>> "%LOG%"
echo [注意] Pod 已啟動，但 localhost:5000 還連不到；請確認一般版後端已關閉。
pause
exit /b 1
:ok
echo [完成] Kubernetes 版後端：http://localhost:5000 >> "%LOG%"
echo [完成] Kubernetes 版後端：http://localhost:5000
start "" http://localhost:5000
pause
