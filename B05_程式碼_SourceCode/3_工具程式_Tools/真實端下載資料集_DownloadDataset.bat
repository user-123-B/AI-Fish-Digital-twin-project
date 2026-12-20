@echo off
chcp 65001 >nul
REM 檔案 File：真實端下載資料集_DownloadDataset.bat
REM 中文：重新下載並建立真實端資料集（需 roboflow_key.txt）
REM English: Re-downloads and rebuilds the real dataset (requires roboflow_key.txt)
REM 執行／位置 Usage：雙擊執行
set PYTHONIOENCODING=utf-8
set PY=python
where python >nul 2>nul || set PY=py
REM 優先使用已裝好套件的 Python 3.11，避免後來新裝的 Python 搶先／Prefer Python 3.11 that has the packages
py -3.11 -c "import flask" >nul 2>nul && set PY=py -3.11
cd /d "%~dp0.."
echo 需要專案根目錄的 roboflow_key.txt（Roboflow Private API Key）
echo 1/2 下載吳郭魚候選資料集 → 6_資料集_Datasets\_candidates（已下載的會略過）
%PY% -m pip install -q roboflow pyyaml
%PY% -u 3_工具程式_Tools\17_download_candidates.py || goto end
echo 2/2 只收真的吳郭魚、類別改學名 → 6_資料集_Datasets\真實端資料集_RealTilapia
%PY% -u 3_工具程式_Tools\18_build_real_dataset.py || goto end
echo 完成。接著重新訓練 best_real.pt（Colab打包上傳_PackForColab.bat），再跑 Colab匯入模型_ImportModels.bat
:end
pause
