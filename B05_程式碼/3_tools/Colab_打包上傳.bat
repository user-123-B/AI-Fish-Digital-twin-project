@echo off
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
set PY=python
where python >nul 2>nul || set PY=py

cd /d "%~dp0.."
if not exist 3_tools\colab_upload mkdir 3_tools\colab_upload
echo 打包真實端 RoboflowFish ...
%PY% -c "import shutil;shutil.make_archive('3_tools/colab_upload/RoboflowFish','zip','6_datasets','RoboflowFish')"
if exist 6_datasets\YoloDataset\images (
  echo 打包虛擬端 YoloDataset ...
  %PY% -c "import shutil;shutil.make_archive('3_tools/colab_upload/YoloDataset','zip','6_datasets','YoloDataset')"
)
copy /y 3_tools\10_train_yolo_colab.ipynb 3_tools\colab_upload\ >nul
echo 完成：到 Colab 上傳 3_tools\colab_upload 裡的筆記本與 zip，跑完會下載 AI_Fish_models.zip
start "" "%~dp0colab_upload"
pause
