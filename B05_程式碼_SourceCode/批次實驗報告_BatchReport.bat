@echo off
chcp 65001 >nul
REM 檔案 File：批次實驗報告_BatchReport.bat
REM 中文：產生批次實驗報告（表格、圖）到 8_實驗結果_Results
REM English: Generates the batch-experiment report (tables, figures) into 8_實驗結果_Results
REM 執行／位置 Usage：雙擊執行（可加 run_id）
set PYTHONIOENCODING=utf-8
set PY=python
where python >nul 2>nul || set PY=py
REM 優先使用已裝好套件的 Python 3.11，避免後來新裝的 Python 搶先／Prefer Python 3.11 that has the packages
py -3.11 -c "import flask" >nul 2>nul && set PY=py -3.11
cd /d "%~dp0"
%PY% 3_工具程式_Tools\19_batch_report.py %*
if exist 8_實驗結果_Results start "" "8_實驗結果_Results"
pause
