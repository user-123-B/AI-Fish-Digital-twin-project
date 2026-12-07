# 後端程式｜Backend

Flask 後端與共用模組。Python 檔名維持英文，因為會被其他程式 import（模組名稱不能用中文或空白）。Python module names stay in English because they are imported by other scripts.

| 檔案 File | 中文說明 | English |
|---|---|---|
| `03_flask_backend.py` | 後端主程式（Flask，port 5000）：接收 Unity 畫面做 YOLOv8 偵測、換算體長體重、記錄批次實驗樣本、真實端照片偵測，並提供儀表板網頁與現場監測站讀取的 API | Main backend server (Flask, port 5000): YOLOv8 detection on Unity frames, length/weight estimation, batch-experiment sampling, real-photo detection, and the APIs used by the dashboard and the field station |
| `12_mock_feeder.py` | 模擬資料餵送器：沒有 Unity 時，產生模擬魚群畫面與偵測資料送給後端，讓儀表板照常有數據（展示備案） | Mock data feeder: generates simulated fish frames and detections for the backend when Unity is not running (demo fallback) |
| `_01_database_setup.py` | 資料庫建立：定義並建立 SQLite 資料表（體型估測、YOLO 偵測、真實端影像、跨域評估、批次實驗等） | Database setup: defines and creates the SQLite tables (size estimates, YOLO detections, real images, domain gap, batch experiments) |
| `batch_experiment.py` | 批次實驗模組（本專題核心）：記錄每一批的真值與樣本，依信心度篩選、姿態校正、中位數彙整算出整批體長體重並與真值比較 | Batch-experiment module (core method): stores ground truth and samples per batch, applies confidence filtering, pose correction and median aggregation, and compares with ground truth |
| `paths.py` | 專案路徑設定：所有程式共用的資料夾位置（改資料夾名稱只要改這裡） | Project path settings shared by every script (change folder names here only) |
| `run_backend.bat` | 後端守護啟動：啟動後端，後端意外停止時 3 秒內自動重新啟動 | Backend watchdog launcher: starts the backend and restarts it within 3 s if it stops |
| `size_estimator.py` | 體型估測核心：針孔相機模型把框寬（像素）換算成體長（公分），再以 W = a·L^b 換算體重；含各魚種正常體長範圍 | Size-estimation core: pinhole-camera conversion from box width (px) to body length (cm), and weight via W = a·L^b; includes normal length ranges per species |
| `underwater_enhance.py` | 水下影像增強：紅色補償與白平衡、CLAHE 提高對比、暗通道去霧，只給 YOLO 看、框畫回原圖 | Underwater image enhancement (red compensation + white balance, CLAHE, dark-channel dehazing) applied only before YOLO detection |
