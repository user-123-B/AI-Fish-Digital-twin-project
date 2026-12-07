# AI Fish 智慧監測系統 — 使用說明

基於 AI 影像辨識之虛擬魚隻體型估測與智慧監測系統（B05 專題）
虛擬端（Unity 紅 / 黑吳郭魚）＋ 真實端（公開資料集的水中吳郭魚影像），同一套 YOLO 偵測 → 針孔相機體長 → 異速生長體重。

| 魚種 | 學名（YOLO 類別：Black_Tilapia／Red_Tilapia） | 異速生長 W = a·L^b | 正常範圍 |
|---|---|---|---|
| 黑色吳郭魚（尼羅吳郭魚） | *Oreochromis niloticus* | a=0.0245, b=2.94（FishBase 29 篇綜合） | 13–40 cm / 46–1257 g |
| 紅色吳郭魚（台灣鯛紅色品系） | *Oreochromis mossambicus × O. niloticus* | a=0.0196, b=2.9868（Jongjaraunsuk & Taparhudee 2022） | 14–35 cm / 52–802 g |

超出正常範圍的偵測（多半是魚被擋住或斜對鏡頭）在 Dashboard 標 ⚠，不納入平均。

## ★ 本題核心：批次實驗（一次估出一整批魚的體長與體重）

**要解決的問題**：不撈魚，只用一支攝影機的影像，估出一整池（一批）吳郭魚的平均體長、平均體重與大小分布。
體長與體重是**同一個問題的兩個輸出**：體長由影像量測，體重由體長換算（W = a·L^b），所以先把體長估準，體重才會準（b≈3，體重誤差約為體長誤差的 3 倍）。

**方法**
1. **YOLOv8 偵測**：一張影像一次框出所有魚（單階段偵測器：backbone 抽特徵 → neck 融合多尺度 → anchor-free head 直接輸出框、類別、信心度），即時處理整群魚。
2. **信心度篩選**：低信心度的框多半是兩尾重疊被框成一個、或只框到半尾，框寬不等於體長 → 只用信心度 ≥ 門檻的框（門檻由校正組自動選，這次是 0.7）。
3. **針孔相機幾何**：體長 = 框寬(px) × 距離(m) ÷ 焦距(px)；焦距由影像寬與相機視角換算。距離由 Unity 引擎提供（實際部署需固定拍攝距離或雙鏡頭測距）。
4. **姿態校正**：魚斜對鏡頭時框變窄（低估）、框太扁時多含尾鰭或重疊（高估）。框「高÷寬」反映姿態 → 體長 × (c0 + c1·框高寬比 + c2·ln 框寬)，係數由校正組以穩健迴歸擬合。
5. **穩健彙整**：整批代表體長取中位數（不被遮擋、框錯的離群值拉偏），平均體重由代表體長以 W = a·L^b 換算（黑、紅吳郭魚各用文獻參數）。

**實驗（驗證）**：Unity 依計畫產生 5 種批次，每尾大小不同、真值已知：
小型（20±2 cm）、中型（26±2.5）、大型（31±2.5）、混合（26±5）各 40 尾，高密度（26±2.5）100 尾（遮擋多）；重複 3 輪。
**第 1 輪 = 校正組**（只用來選門檻、擬合校正係數），**第 2、3 輪 = 測試組**（結果只看這兩輪，避免自己驗自己）。

**結果（2026/10/26 實驗，測試組 10 批）**：

| 方法（逐步加入解法） | 整批平均體長誤差 | 整批平均體重誤差 | 單尾體長誤差 |
|---|---|---|---|
| ① 原始：YOLOv8 框全部量、取平均 | 9.0% | 38.2% | 23.6% |
| ② + 信心度篩選 | 4.0% | 11.7% | 15.8% |
| ③ + 姿態校正 | 5.2% | 22.0% | 10.8% |
| **④ 本方法：+ 中位數穩健彙整** | **3.1%** | **9.3%** | 10.8% |
| ⑤ 理想框（引擎投影，上限參考） | 3.1% | 11.1% | 6.6% |

結論：誤差主要來自 YOLOv8 框的品質（重疊、半尾、姿態），三個解法加起來，把整批體長誤差從 9.0% 降到 3.1%，和「完美框」一樣準。完整表格、圖、實驗報告在 `8_實驗結果_Results\批次實驗_1026_173254_BatchRun\`。

**操作**
1. `啟動系統_StartSystem.bat`（或 `錄影展示_RecordDemo.bat`）→ Unity 按 Play
2. Dashboard「批次實驗」分頁 → 按「▶ 開始批次實驗」
   - 不用 Dashboard 也可以：在 Unity 的 `Assets\Assets\Script\` 放一個 `BATCH_START.flag`（內容例：`repeats=3;seconds=40`），按 Play 就自動開始（後端沒開會自動啟動）
3. 跑完雙擊 `批次實驗報告_BatchReport.bat` → `8_實驗結果_Results\<實驗編號>\` 產生 5 張表（CSV）、5 張圖、`實驗報告.md`

相關程式：`2_後端_Backend/batch_experiment.py`（API、統計、校正）、Unity `BatchExperiment.cs`（自動建立，不用手動掛）、`BoidManager.cs`（每尾隨機大小、`Respawn`）、`3_工具程式_Tools/19_batch_report.py`（報告）。

## 資料夾

| 資料夾 | 內容 |
|---|---|
| `啟動系統_StartSystem.bat` | **平常用這個**：開後端 + Dashboard，再到 Unity 按 Play；視窗會顯示本機 IP（給現場監測站用） |
| `模擬展示_SimDemo.bat` | 沒開 Unity 時用：後端 + 模擬餵送器 + Dashboard（後端已開會沿用） |
| `錄影展示_RecordDemo.bat` | 錄影用：後端 + Dashboard 自動輪播各分頁（`#demo`） |
| `安裝套件_Install.bat` | 第一次使用：安裝 Python 套件 |
| `批次實驗報告_BatchReport.bat` | 批次實驗跑完後：輸出表格、圖、實驗報告到 `8_實驗結果_Results/` |
| `1_儀表板_Dashboard/` | 網頁儀表板 `index.html`：總覽 → 批次實驗 → 體型分析 → 跨域對照 → 即時日誌（上方分頁、左右箭頭、鍵盤 ← → 切換；右上角「導覽」重看新手導覽） |
| `2_後端_Backend/` | Flask 後端 `03_flask_backend.py`、批次實驗 `batch_experiment.py`、體型估測 `size_estimator.py`、水下增強 `underwater_enhance.py`（儀表板「跨域對照」可切換）、資料庫 `_01_database_setup.py`、模擬餵送器 `12_mock_feeder.py`、路徑設定 `paths.py` |
| `3_工具程式_Tools/` | 資料集與訓練工具（Roboflow 下載篩選、YOLO 訓練、Colab 筆記本、圖庫重建、跨域評估、批次實驗報告） |
| `4_Unity腳本_UnityScripts/` | Unity C# 腳本備份（實際掛在 `D:\unity2022\UnderWater project\Assets\Assets\Script`） |
| `5_模型權重_Models/` | `best_real.pt`（真實端）、`best_sim.pt`（虛擬端）、`yolov8n.pt`、訓練圖表 |
| `6_資料集_Datasets/` | `真實端資料集_RealTilapia/`（真實端，只收吳郭魚、類別 Black_Tilapia／Red_Tilapia，見下方「真實端資料」）、`虛擬端資料集_SimTilapia/`（虛擬端 1500 張）、`_old_真實端資料集_RealTilapia/`（舊版單尾離水照片，只供訓練）、`reference/`（體長體重文獻 CSV） |
| `7_執行資料_Runtime/` | 執行時自動產生：`fish_ecosystem.db`、真實端圖庫、虛擬端畫面 |
| `8_實驗結果_Results/` | 批次實驗報告（`批次實驗_1026_173254_BatchRun/`）與報告書數據分析程式（`報告書分析_ReportAnalysis/`） |
| `9_現場監測站_FieldStation/` | 樹莓派 4 現場端（Django）：讀批次結果 → 可信度燈號、可信才投餵（Arduino 控制 SG90，回報確認）、平板／手機掃 QR Code 開啟網頁，見下方「現場監測站」 |
| `0_說明文件_Docs/` | 本說明、`00_完整執行手冊_FullManual.md`（架構、方法、結果、口試問答總整理）、`02_系統操作步驟_SystemSteps.txt`、`03_樹莓派監測站操作步驟_PiStationSteps.txt`、`04_監測站參數設定對照_StationSettings.txt`、`05_監測站實機測試清單_StationTestChecklist.txt` |
| `報告書/` | `1_專題報告書`、`2_成果簡報`（6 分鐘簡報）、`3_海報DM書背`、`4_架構圖`（drawio）、`5_發表準備`（問答準備） |
| `遠端觸控展示_RemoteDemo.bat` | 成果展：產生公開網址與 QR Code，手機／平板遠端操作儀表板 |
| `_封存_Archive/` | 已不使用的檔案（原始下載資料集、舊模型壓縮檔、舊版程式），確認不需要可整個刪除 |
| `roboflow_key.txt` | Roboflow 私人金鑰，**不要上傳或分享** |

## 日常操作

1. 雙擊 `啟動系統_StartSystem.bat`（後端視窗不要關）
2. 打開 Unity `UnderWater project` → 場景 `oceanSampleScene` → **Play**
   - `SizeEstimator`：每秒把側面魚的框寬、深度、真實體長送後端 → 總覽 / 體型分析 / 日誌
   - `YoloDetectionOverlay`：送畫面給後端 YOLO（best_sim.pt）→ 總覽、跨域對照的虛擬端畫面
3. Dashboard「跨域對照」：左虛擬端、右真實端、下方 domain gap 2×2

## 尺度設定（虛擬端數據合理的關鍵）

Unity 場景 1 單位 = **0.32 m**（`worldScale`，在 `SizeEstimator` / `YoloDetectionOverlay` 的 Inspector 可調）。
魚模型 0.65～1.0 單位 → 體長約 21～33 cm、體重約 100～700 g，符合養殖吳郭魚上市規格。
只量「側面」朝向相機的魚（實務上養殖場相機也只量側面魚），框寬用魚模型頂點投影，與真值比對算 MAE / MAPE。

## 實驗結果（class-agnostic，真實端測試集 178 張水中吳郭魚）

| 訓練 → 測試 | mAP@0.5 | P | R |
|---|---|---|---|
| 合成 → 合成 | 0.550 | 0.721 | 0.461 |
| 合成 → 真實 | 0.022 | 0.099 | 0.054 |
| 真實 → 合成 | 0.007 | 0.102 | 0.026 |
| 真實 → 真實 | 0.888 | 0.827 | 0.813 |

Domain gap：合成模型換到真實影像 mAP@0.5 下降 96.0% → 真實端需用真實資料訓練。

偵測信心門檻 0.4：測試集 Precision 83%、Recall 76%、平均 IoU 0.84（`8_實驗結果_Results\報告書分析_ReportAnalysis\真實端評估結果.txt`）。
Dashboard 真實端圖庫 60 張（含黑色魚 40 張、紅色魚 23 張）：平均體長 24.2 cm／342 g（黑 24.2 cm／345 g、紅 23.5 cm／287 g）。
**注意**：公開資料集沒有拍攝距離，這裡的體長體重是「族群參考校正」（中位體長對齊 26 cm）後的估計，只供對照，**不代表體長量測準確度**；真實端驗證的是**偵測能力**（P／R）。原資料集漏標（模型有把握卻沒有標註）的照片不收進圖庫。

## 真實端資料（只收真的吳郭魚）

全部來自 Roboflow Universe 公開資料集，類別本身就是吳郭魚；混有其他魚種（鮭魚、虱目魚、鯰魚…）的資料集整份不用。

| 來源 | 內容 | 用途 |
|---|---|---|
| tesis（tesis-3wn8r/tesis-ry0xn） | 水中・清水池底的尼羅吳郭魚群（黑） | 訓練 + 圖庫 |
| tank52（tilapia-52hng/tilapia-2-pjo6c） | 水中・養殖水槽側拍，紅黑混養；依魚身紅度分黑/紅，不明確的整張不收 | 訓練 + 圖庫 |
| redpond（fyp-1zfva/red-tilapia-detection） | 紅吳郭魚，只收逐張挑過的水中照片 | 訓練 + 圖庫 |
| tankclose（tilapia-monitoring） | 水族箱近拍黑色吳郭魚（挑過） | 只訓練 |
| ijui（舊版 真實端資料集_RealTilapia） | 單尾整條魚（黑/紅） | 只訓練 |

## 真實端相機校正（需要）

照片只有像素，沒有「相機離魚多遠」，像素換不成公分 → **一定要校正**。
- 公開資料集各自拍攝距離不同 → **每個資料來源一組校正**（Dashboard「真實端相機校正」表格）。
- 沒有實測距離時用**族群參考校正**：該來源魚身長中位數對齊養殖吳郭魚 26 cm（約 300–400 g），等同用「已知體長的參考魚」校正。
- 自己架相機時：量一尾魚的實際體長，在 Dashboard 點那尾魚、輸入體長 →「以一尾已知體長校正」，最準。
- 魚身長用框寬高一起反推（斜放的魚不會被低估）。

## 工具（3_工具程式_Tools）

| 檔案 | 用途 |
|---|---|
| `真實端重建圖庫_RebuildGallery.bat` | 用 best_real.pt 重建 Dashboard 真魚圖庫（水中、黑/紅各半、無人或雜物）並重做族群參考校正 |
| `真實端下載資料集_DownloadDataset.bat` | `17` 下載吳郭魚公開資料集 → `18` 只收真吳郭魚、類別 Black_Tilapia／Red_Tilapia → 真實端資料集_RealTilapia（需 roboflow_key.txt） |
| `Colab打包上傳_PackForColab.bat` → `10_train_yolo_colab.ipynb` | 在 Colab GPU 訓練兩個模型 |
| `Colab匯入模型_ImportModels.bat` | 把 Colab 下載的 AI_Fish_models.zip 匯入 5_模型權重_Models，並在本機重新評估跨域 2×2、重建圖庫（`13_real_fish_eval.py`） |
| `19_batch_report.py` | 批次實驗報告（由 `批次實驗報告_BatchReport.bat` 呼叫） |
| `16_validate_allometric.py` | 異速生長係數與文獻比對（出圖） |

## 虛擬端重新擷取訓練資料

在 Unity 專案根目錄（`D:\unity2022\UnderWater project`）放一個 `CAPTURE_DATASET.flag`（內容寫張數，如 1500），按 Play 會自動擷取到 `虛擬端資料集_SimTilapia/`；完成後把 flag 改名或刪除，並把 虛擬端資料集_SimTilapia 複製到 `6_資料集_Datasets/`。

## 現場監測站（9_現場監測站_FieldStation，樹莓派 4）

專題後端算出一整批魚的平均體長、體重與合格樣本數後，樹莓派每 10 秒讀取 `/api/batch/results`，
判斷「這個估測能不能相信」，用 LED 燈號提醒現場，並且**只有估測可信時才投餵**（SG90 伺服馬達模擬投餵器）。
詳細接線、部署、測試情境見 `9_現場監測站_FieldStation\README.md`。

1. 電腦：`啟動系統_StartSystem.bat`，記下視窗顯示的 IPv4（例如 10.35.135.55）。Windows 防火牆需允許 Python 使用目前的網路（或開放 TCP 5000）。
2. 樹莓派：上傳 `9_現場監測站_FieldStation\esd-fishpond_1129c.zip` 解壓，依 `0_說明文件_Docs\03_樹莓派監測站操作步驟_PiStationSteps.txt` 設定開機自動啟動（`bash deploy/install_autostart.sh`；插電即啟動監測站）；筆電執行 `監測站QR_StationQR.bat` 產生 QR Code，平板掃描開啟。
3. 在監測站「系統設定」頁把專題後端網址改成 `http://<電腦IPv4>:5000`。
4. Unity 開始批次實驗 → 燈號：量測中（黃燈流水）→ 估測可信（綠燈，自動投餵）／樣本不足（黃燈雙閃）／體型異常（紅燈）。

## 限制與部署條件（口試常問，數據見 `8_實驗結果_Results\報告書分析_ReportAnalysis\邏輯補強分析結果.txt`）

| 問題 | 回答 |
|---|---|
| 深度由 Unity 引擎提供，實際池子沒有 | 刻意控制變因，只看「框的品質」造成的誤差（3.1%）。實際部署改成**固定拍攝距離**：相機距觀察區 1 m、只量 1 m ±30% 內的魚，用同一份實驗樣本模擬，整批體長誤差 **6.5%**（測試組 10 批）；距離越遠誤差越大（2 m 約 10.9%、3 m 約 21%），範圍越窄樣本越少，需延長拍攝時間 |
| 真實端 24.2 cm 是不是準 | 不宣稱。族群參考校正會讓中位數接近參考值，真實端只驗證偵測能力（P 0.84、R 0.80） |
| 「可信」怎麼判斷、能不能更嚴 | 合格樣本 ≥ 30（控制隨機誤差，5.4.8 節）＋平均體長在正常範圍。測試過 bootstrap 95% 信賴區間：只涵蓋 10/15 批（同一尾魚被多幀重複量到，樣本不獨立），且信賴區間、樣本數、分布寬度都和實際誤差幾乎不相關，所以不加；殘餘偏差（最大 8.7%）需定期撈幾尾實測校正 |
| 估計總重怎麼來 | 估測平均體重 × 放養尾數（養殖場放養時已知尾數；計數不是本題範圍） |
| 投餵率依據 | 現場監測站依估測平均體重查 FAO 吳郭魚投餵表（>250 g 為 2–1.5%） |
| 硬體為什麼這些 | 只留「估測 → 判斷 → 動作」主線：樹莓派 4（判斷可信、算投餵量）、LED（可信度燈號）、Arduino UNO＋SG90（投餵器控制器）。與主線無關的 DHT22、Pi Camera、7 吋螢幕（常 No signal，改用平板／手機看網頁）已拿掉 |
| Arduino 做什麼 | 樹莓派用 UART 送 `FEED n`，Arduino 用硬體計時 PWM 轉馬達（樹莓派軟體 PWM 會抖），轉完回報 `DONE n`，樹莓派收到才記「已確認投餵」；樹莓派當機或斷線時 Arduino 不會亂轉；馬達電源也不經過樹莓派 |

## 注意

- 筆電記憶體不足時（同時開 Unity、Docker、Visual Studio、Chrome）Python 載入 YOLO 會 `MemoryError` 或當掉 → 先關掉不用的程式。
- YOLO 訓練請用 Colab（本機 CPU 會當機）。
- 沒開 Unity 時用 `模擬展示_SimDemo.bat`；開 Unity 按 Play 前請先關掉「模擬餵送器」視窗，避免兩份數據混在一起。
