# 模型權重｜Model Weights

| 檔案 File | 中文說明 | English |
|---|---|---|
| `best_sim.pt` | 虛擬端 YOLOv8n 模型（Unity 合成影像 1,500 張訓練；類別 Black_Tilapia／Red_Tilapia） | YOLOv8n trained on 1,500 Unity synthetic images |
| `best_real.pt` | 真實端 YOLOv8n 模型（Roboflow 真魚 616 張訓練；測試 mAP@0.5 = 0.888） | YOLOv8n trained on 616 real tilapia photos (test mAP@0.5 = 0.888) |
| `yolov8n.pt` | Ultralytics 官方預訓練權重（訓練起點） | Official Ultralytics pretrained weights (training start point) |
| `fish_sim_results.png`／`fish_real_results.png` | 訓練過程曲線（損失、mAP） | Training curves |
| `fish_sim_confusion_matrix.png`／`fish_real_confusion_matrix.png` | 混淆矩陣 | Confusion matrices |

後端由 `2_後端_Backend/paths.py` 的 MODELS 讀取這個資料夾。The backend loads models from here via paths.py.
