# 工具程式｜Tools

資料集下載與建立、YOLOv8 訓練、評估、報告產生、展示用 QR Code。Dataset building, training, evaluation, report and demo utilities.

| 檔案 File | 中文說明 | English |
|---|---|---|
| `09_train_yolo.py` | YOLOv8 訓練（本機）：虛擬端用 Unity 合成資料、真實端用 Roboflow 真魚資料集，訓練出 best_sim.pt／best_real.pt | Local YOLOv8 training for the simulated (Unity) and real (Roboflow) datasets, producing best_sim.pt / best_real.pt |
| `13_real_fish_eval.py` | 真實端評估：2×2 跨域評估（合成／真實訓練 × 合成／真實測試），並重建儀表板的真實端圖庫與族群參考校正 | Real-side evaluation: 2×2 domain-gap test (sim/real training × sim/real testing) and rebuild of the dashboard real-photo gallery with population calibration |
| `16_validate_allometric.py` | 異速生長公式驗證：比較系統使用的 W = a·L^b 係數與文獻（FishBase 等） | Validates the system length–weight coefficients (W = a·L^b) against literature values (FishBase etc.) |
| `17_download_candidates.py` | 下載候選真魚資料集：從 Roboflow Universe 下載水中吳郭魚候選資料集（需私人 API 金鑰） | Downloads candidate underwater tilapia datasets from Roboflow Universe (requires a private API key) |
| `18_build_real_dataset.py` | 建立真實端資料集：只收真的黑／紅吳郭魚，統一類別為 Black_Tilapia／Red_Tilapia，切分 train／valid／test | Builds the real dataset: keeps only black/red tilapia, unifies classes to Black_Tilapia / Red_Tilapia, and splits train/valid/test |
| `19_batch_report.py` | 批次實驗報告產生器：把批次實驗結果整理成報告用的表格（CSV）、圖（PNG）與文字 | Batch-experiment report generator: exports tables (CSV), figures (PNG) and a text summary for the report |
| `Colab匯入模型_ImportModels.bat` | 匯入 Colab 訓練好的模型（AI_Fish_models.zip）到 5_模型權重_Models，並重建真實端圖庫 | Imports the models trained on Colab (AI_Fish_models.zip) into 5_模型權重_Models and rebuilds the real gallery |
| `Colab打包上傳_PackForColab.bat` | 打包資料集與訓練筆記本，準備上傳到 Google Colab 訓練 | Packs the datasets and the training notebook for upload to Google Colab |
| `remote_tunnel.py` | 遠端觸控展示：用 Cloudflare Tunnel 把本機儀表板開成公開網址並產生 QR Code | Remote touch demo: exposes the local dashboard through a Cloudflare Tunnel and creates a QR code |
| `station_qr.py` | 監測站 QR Code：在同一網路自動尋找樹莓派監測站（port 8000），產生給平板／手機掃描的 QR Code | Field-station QR code: finds the Raspberry Pi station (port 8000) on the local network and creates a QR code for tablets/phones |
| `真實端下載資料集_DownloadDataset.bat` | 重新下載並建立真實端資料集（需 roboflow_key.txt） | Re-downloads and rebuilds the real dataset (requires roboflow_key.txt) |
| `真實端重建圖庫_RebuildGallery.bat` | 用真實端模型重建儀表板的真實端圖庫並做族群參考校正 | Rebuilds the dashboard real-photo gallery with the real model and redoes population calibration |
| `colab_pack.py` | 把資料集打包成 Colab 用的 zip（壓縮檔內資料夾名稱維持 RoboflowFish／YoloDataset，與筆記本一致） | Packs the datasets into zip files for Google Colab (inner folder names match the notebook) |
| `10_train_yolo_colab.ipynb` | Google Colab 訓練筆記本（GPU 訓練 best_sim.pt／best_real.pt 與 2×2 評估） | Google Colab notebook for GPU training and the 2×2 evaluation |
