@echo off
chcp 65001 >nul
REM 檔案 File：Colab匯入模型_ImportModels.bat
REM 中文：匯入 Colab 訓練好的模型（AI_Fish_models.zip）到 5_模型權重_Models，並重建真實端圖庫
REM English: Imports the models trained on Colab (AI_Fish_models.zip) into 5_模型權重_Models and rebuilds the real gallery
REM 執行／位置 Usage：雙擊執行
set PYTHONIOENCODING=utf-8
set PY=python
where python >nul 2>nul || set PY=py
REM 優先使用已裝好套件的 Python 3.11，避免後來新裝的 Python 搶先／Prefer Python 3.11 that has the packages
py -3.11 -c "import flask" >nul 2>nul && set PY=py -3.11
cd /d "%~dp0.."
echo [1/2] 匯入最新的 AI_Fish_models*.zip（下載資料夾）→ 5_模型權重_Models
%PY% -c "import zipfile,glob,os;fs=glob.glob(os.path.expanduser('~/Downloads/AI_Fish_models*.zip'));assert fs,'找不到 AI_Fish_models.zip';f=max(fs,key=os.path.getmtime);z=zipfile.ZipFile(f);[z.extract(x,'5_模型權重_Models') for x in z.namelist() if x.endswith(('.pt','.png'))];print('  來源',f)" || goto end
echo [2/2] 在本機重新評估跨域 2x2、重建真實端圖庫（結果寫入儀表板）
%PY% -u 3_工具程式_Tools\13_real_fish_eval.py --gallery 60 --enhance off
echo 完成！重新啟動後端即可。
:end
pause
