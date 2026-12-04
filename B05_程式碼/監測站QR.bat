@echo off
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
set PY=python
where python >nul 2>nul || set PY=py
cd /d "%~dp0"
echo ============================================
echo   AI Fish 成果展 — 現場監測站 QR Code
echo   筆電、樹莓派、平板請連同一個網路（手機熱點）
echo   若已執行「遠端觸控展示.bat」，會一併放上儀表板 QR
echo ============================================
%PY% 3_tools\station_qr.py %*
pause
