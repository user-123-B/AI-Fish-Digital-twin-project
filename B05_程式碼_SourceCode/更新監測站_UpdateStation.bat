@echo off
chcp 65001 >nul
REM 檔案 File：更新監測站_UpdateStation.bat
REM 中文：把電腦上改好的監測站網頁複製到樹莓派（需輸入樹莓派密碼）
REM English: Copies the updated field-station page to the Raspberry Pi (asks for the Pi password)
REM 執行／位置 Usage：樹莓派開機、和筆電連同一個熱點後雙擊執行
set PYTHONIOENCODING=utf-8
set PY=python
where python >nul 2>nul || set PY=py
REM 優先使用已裝好套件的 Python 3.11／Prefer Python 3.11 that has the packages
py -3.11 -c "import flask" >nul 2>nul && set PY=py -3.11
cd /d "%~dp0"
echo ============================================
echo   AI Fish - update field station page
echo ============================================
%PY% 3_工具程式_Tools\update_station.py %*
