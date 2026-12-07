@echo off
chcp 65001 >nul
REM 檔案 File：真實端重建圖庫_RebuildGallery.bat
REM 中文：用真實端模型重建儀表板的真實端圖庫並做族群參考校正
REM English: Rebuilds the dashboard real-photo gallery with the real model and redoes population calibration
REM 執行／位置 Usage：雙擊執行
set PYTHONIOENCODING=utf-8
set PY=python
where python >nul 2>nul || set PY=py
cd /d "%~dp0.."
echo 用 5_模型權重_Models\best_real.pt 重建儀表板真實端圖庫（水中、黑/紅吳郭魚各半、無人或雜物），並做族群參考校正
%PY% -u 3_工具程式_Tools\13_real_fish_eval.py --skip-val --gallery 60 --enhance off > 7_執行資料_Runtime\gallery_log.txt 2>&1
type 7_執行資料_Runtime\gallery_log.txt
pause
