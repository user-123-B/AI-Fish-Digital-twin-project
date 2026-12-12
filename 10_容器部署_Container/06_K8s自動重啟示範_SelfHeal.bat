@echo off
chcp 65001 >nul
REM 檔案 File：06_K8s自動重啟示範_SelfHeal.bat
REM 中文：示範 Kubernetes 自動復原：故意結束 Pod 裡的後端，看 Kubernetes 自動把它重新啟動
REM English: Demo Kubernetes self-healing by killing the backend inside the pod
REM 執行／位置 Usage：雙擊執行（先執行 05_K8s部署）
setlocal
cd /d "%~dp0\.."
if not exist "%~dp0logs" mkdir "%~dp0logs"
set C=10_容器部署_Container
set IMG=bobbq/aifish-backend:1.0

set POD=
for /f "delims=" %%p in ('kubectl -n aifish get pod -l app^=aifish-backend -o jsonpath^="{.items[0].metadata.name}"') do set POD=%%p
if "%POD%"=="" ( echo [失敗] 找不到後端 Pod，請先執行 05_K8s部署_Deploy.bat & pause & exit /b 1 )
echo ===== 目前狀態（注意 RESTARTS 欄）=====
kubectl -n aifish get pod %POD%
echo.
echo ===== 模擬後端當掉：結束 %POD% 裡的後端程式 =====
kubectl -n aifish exec %POD% -- sh -c "kill 1"
echo.
echo ===== Kubernetes 偵測到容器結束，自動重新啟動（每 5 秒更新一次）=====
for /l %%i in (1,1,24) do (
  timeout /t 5 /nobreak >nul
  kubectl -n aifish get pod %POD% --no-headers
  curl -s -o nul -m 3 http://localhost:5000/health && goto ok
)
echo [注意] 2 分鐘內尚未恢復，可執行 kubectl -n aifish get pod 查看
pause
exit /b 1
:ok
echo.
echo [完成] 後端已自動恢復，RESTARTS 次數加 1；不需要人去重開，資料也還在（持久磁碟）。
kubectl -n aifish get pod %POD%
kubectl -n aifish get pod %POD% > "%~dp0logs\selfheal.log" 2>&1
kubectl -n aifish describe pod %POD% | findstr /i "Restart Liveness Last State Reason" >> "%~dp0logs\selfheal.log" 2>&1
pause
