@echo off
chcp 65001 >nul
REM 檔案 File：Colab打包上傳_PackForColab.bat
REM 中文：打包資料集與訓練筆記本，準備上傳到 Google Colab 訓練
REM English: Packs the datasets and the training notebook for upload to Google Colab
REM 執行／位置 Usage：雙擊執行
set PYTHONIOENCODING=utf-8
set PY=python
where python >nul 2>nul || set PY=py
REM 優先使用已裝好套件的 Python 3.11，避免後來新裝的 Python 搶先／Prefer Python 3.11 that has the packages
py -3.11 -c "import flask" >nul 2>nul && set PY=py -3.11

cd /d "%~dp0.."
echo 打包資料集（真實端必傳、虛擬端有才傳）...
%PY% 3_工具程式_Tools\colab_pack.py
copy /y 3_工具程式_Tools\10_train_yolo_colab.ipynb 3_工具程式_Tools\colab_upload\ >nul
echo 完成：到 Colab 上傳 3_工具程式_Tools\colab_upload 裡的筆記本與 zip，跑完會下載 AI_Fish_models.zip
start "" "%~dp0colab_upload"
pause
