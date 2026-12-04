@echo off
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
set PY=python
where python >nul 2>nul || set PY=py
cd /d "%~dp0.."
echo [1/2] 匯入最新的 AI_Fish_models*.zip（下載資料夾）→ 5_models
%PY% -c "import zipfile,glob,os;fs=glob.glob(os.path.expanduser('~/Downloads/AI_Fish_models*.zip'));assert fs,'找不到 AI_Fish_models.zip';f=max(fs,key=os.path.getmtime);z=zipfile.ZipFile(f);[z.extract(x,'5_models') for x in z.namelist() if x.endswith(('.pt','.png'))];print('  來源',f)" || goto end
echo [2/2] 在本機重新評估跨域 2x2、重建真實端圖庫（結果寫入儀表板）
%PY% -u 3_tools\13_real_fish_eval.py --gallery 60 --enhance off
echo 完成！重新啟動後端即可。
:end
pause
