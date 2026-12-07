@echo off
chcp 65001 >nul
REM 檔案 File：監測站QR_StationQR.bat
REM 中文：產生現場監測站網頁的 QR Code
REM English: Creates the QR code for the field-station web page
REM 執行／位置 Usage：雙擊執行
set PYTHONIOENCODING=utf-8
set PY=python
where python >nul 2>nul || set PY=py
cd /d "%~dp0"
echo ============================================
echo   AI Fish 成果展 — 現場監測站 QR Code
echo   筆電、樹莓派、平板請連同一個網路（手機熱點）
echo   若已執行「遠端觸控展示_RemoteDemo.bat」，會一併放上儀表板 QR
echo ============================================
%PY% 3_工具程式_Tools\station_qr.py %*
pause
