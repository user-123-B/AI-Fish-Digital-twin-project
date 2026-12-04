@echo off
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
set PY=python
where python >nul 2>nul || set PY=py
cd /d "%~dp0.."
echo 用 5_models\best_real.pt 重建儀表板真實端圖庫（水中、黑/紅吳郭魚各半、無人或雜物），並做族群參考校正
%PY% -u 3_tools\13_real_fish_eval.py --skip-val --gallery 60 --enhance off > 7_runtime\gallery_log.txt 2>&1
type 7_runtime\gallery_log.txt
pause
