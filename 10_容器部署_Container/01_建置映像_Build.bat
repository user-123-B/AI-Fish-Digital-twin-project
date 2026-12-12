@echo off
chcp 65001 >nul
REM 檔案 File：01_建置映像_Build.bat
REM 中文：建置 AI Fish 後端容器映像 bobbq/aifish-backend:1.0（第一次約 5～15 分鐘，需下載 PyTorch）
REM English: Build the AI Fish backend image
REM 執行／位置 Usage：雙擊執行；建置過程存在 logs\build.log
setlocal
cd /d "%~dp0\.."
if not exist "%~dp0logs" mkdir "%~dp0logs"
set C=10_容器部署_Container
set IMG=bobbq/aifish-backend:1.0

echo 建置映像 %IMG% 中（第一次需下載 PyTorch 等套件，約 5～15 分鐘）...
echo 過程記錄：%~dp0logs\build.log
docker build --progress=plain -f %C%\Dockerfile -t %IMG% . > "%~dp0logs\build.log" 2>&1
if errorlevel 1 (
  echo.
  echo [失敗] 建置失敗，最後幾行記錄：
  powershell -NoProfile -Command "Get-Content -Encoding UTF8 '%~dp0logs\build.log' -Tail 25"
  echo [失敗]>> "%~dp0logs\build.log"
) else (
  echo [完成]>> "%~dp0logs\build.log"
  echo.
  echo [完成] 映像建置成功：
  docker images %IMG%
)
pause
