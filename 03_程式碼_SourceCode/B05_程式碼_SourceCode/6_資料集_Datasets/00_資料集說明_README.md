# 資料集｜Datasets

本資料夾有三組資料，後端與工具程式透過 `2_後端_Backend/paths.py` 讀取（REAL_DATA、SIM_DATA、REFERENCE）。
Three datasets, referenced through `paths.py` (REAL_DATA, SIM_DATA, REFERENCE).

## 1. 真實端資料集_RealTilapia｜Real tilapia photos (YOLO format)

- 用途 Purpose：訓練與測試真實端模型 `best_real.pt`（測試集 mAP@0.5 = 0.888，報告書表 4.9）。
- 格式 Format：YOLO（`images/*.jpg` + `labels/*.txt`，每行 `class cx cy w h`），設定檔 `data.yaml`。
- 類別 Classes：`0 Black_Tilapia` 黑色吳郭魚（尼羅吳郭魚 *Oreochromis niloticus*）；`1 Red_Tilapia` 紅色吳郭魚（*O. mossambicus × O. niloticus*）。
- 來源 Sources：Roboflow Universe 公開資料集（只收吳郭魚、混有其他魚種的不用），由 `3_工具程式_Tools/18_build_real_dataset.py` 建立：

| 代號 Key | Roboflow 資料集 | 內容 |
|---|---|---|
| tesis | tesis-3wn8r / tesis-ry0xn | 水中、清水池底的尼羅吳郭魚群（黑） |
| tank52 | tilapia-52hng / tilapia-2-pjo6c | 水中、養殖水槽側拍，紅黑混養（依魚身顏色分黑／紅） |
| redpond | fyp-1zfva / red-tilapia-detection | 紅吳郭魚，人工挑選的水中照片 |
| tankclose | tilapia-monitoring / tilapia-detection | 水族箱近拍的黑色吳郭魚（只用於訓練） |
| ijui | 舊版真實端資料集（單尾整條魚，黑／紅） | 只用於訓練，增加外觀多樣性 |

| 切分 Split | 影像 Images | 黑魚框 Black boxes | 紅魚框 Red boxes | 來源組成 |
|---|---|---|---|---|
| train | 616 | 2,732 | 425 | ijui 318、tesis 140、tank52 101、tankclose 38、redpond 19 |
| valid | 74 | 702 | 62 | tesis 40、tank52 29、redpond 5 |
| test | 178 | 2,804 | 31 | tesis 162、tank52 14、redpond 2 |

> 檔名開頭（例 `tesis__img_02898_jpg.jpg`）就是來源代號。同一張原圖不會同時出現在不同 split。
> 展示當天要上傳的照片放在桌面 `真實端上傳範例`（篩選過、檔名保留來源代號，上傳時後端會自動套用該來源的相機校正）。

## 2. 虛擬端資料集_SimTilapia｜Unity synthetic images

- 用途 Purpose：訓練虛擬端模型 `best_sim.pt`，並做 2×2 跨域評估。
- 內容 Content：Unity 虛擬魚池自動擷取的 1,500 張 640×640 影像與 YOLO 標註（`YoloDatasetCapture.cs`），類別 `black_tilapia`、`red_tilapia`（後端載入時自動對應成 Black_Tilapia／Red_Tilapia）。
- 訓練時 `09_train_yolo.py` 會自動在這裡產生 `_split/`（train／val 切分）。

## 3. 參考資料_Reference｜Length–weight references

| 檔案 File | 說明 |
|---|---|
| `tilapia_length_weight_reference.csv` | 吳郭魚體長－體重文獻係數（FishBase 尼羅吳郭魚 38 筆研究、紅吳郭魚 Jongjaraunsuk & Taparhudee 2022） |
| `my_tilapia_measurements_template.csv` | 自行量測魚隻的填寫範本（給 16_validate_allometric.py 比對） |

> 下載資料集需要 Roboflow 私人金鑰 `roboflow_key.txt`，該檔不得上傳或分享。
