@echo off
chcp 65001 >nul
REM 檔案 File：監測站QR_StationQR.bat
REM 中文：產生現場監測站網頁的 QR Code
REM English: Creates the QR code for the field-station web page
REM 執行／位置 Usage：雙擊執行
set PYTHONIOENCODING=utf-8
set PY=python
where python >nul 2>nul || set PY=py
REM 優先使用已裝好套件的 Python 3.11，避免後來新裝的 Python 搶先／Prefer Python 3.11 that has the packages
py -3.11 -c "import flask" >nul 2>nul && set PY=py -3.11
cd /d "%~dp0"
echo ============================================
echo   AI Fish 成果展 — 現場監測站 QR Code
echo   筆電、樹莓派、平板請連同一個網路（手機熱點）
echo   (RemoteDemo already running: dashboard QR is shown too)
echo ============================================
%PY% 3_工具程式_Tools\station_qr.py %*
pause
