# Unity 腳本（備份）｜Unity Scripts (backup)

實際使用的是 Unity 專案 `Assets/Script` 裡的同名檔案（兩邊內容相同）。C# 檔名必須和類別名稱一樣，所以維持英文，不能改名。The live copies are in the Unity project; C# file names must match class names, so they stay in English.

| 檔案 File | 中文說明 | English |
|---|---|---|
| `AutoDatasetCapture.cs` | 自動掛上合成資料擷取器：專案根目錄有 CAPTURE_DATASET.flag 時，按 Play 自動擷取訓練資料 | Auto-attaches the dataset capturer when CAPTURE_DATASET.flag exists in the Unity project root |
| `BatchExperiment.cs` | 批次實驗控制器：依實驗計畫逐批生成魚群、送出每尾真值、收樣後結束該批 | Batch-experiment controller: spawns each planned batch of fish, sends ground truth, samples, then ends the batch |
| `Boid.cs` | 單尾魚的群游行為（Boids：分離、對齊、內聚）；isBackground 標記背景魚 | Single-fish schooling behaviour (Boids: separation, alignment, cohesion); isBackground marks background fish |
| `BoidBoundingBoxDrawer.cs` | 舊版引擎投影框繪製（直接用 3D 座標畫框，只供除錯對照，展示用 YoloDetectionOverlay） | Legacy engine-projection box drawer (debug reference only; the demo uses YoloDetectionOverlay) |
| `BoidManager.cs` | 魚群管理：生成黑／紅吳郭魚、體型隨機分布；批次實驗換魚群時保留背景魚 | Fish-school manager: spawns black/red tilapia with random sizes; keeps background fish when a new batch is spawned |
| `FishGeom.cs` | 魚隻幾何工具：投影框、真實體長、側面判定（多支腳本共用） | Fish geometry helpers: projected boxes, true body length and side-view test (shared by several scripts) |
| `FishModelImporter.cs` | 匯入魚模型時自動開啟可讀取網格（量測頂點需要） | Editor import hook that makes fish meshes readable (needed for vertex measurement) |
| `Grass.cs` | 水草隨水流擺動的效果 | Sway animation for underwater grass |
| `Motor.cs` | 增氧機馬達旋轉與引擎聲 | Aerator motor rotation and engine sound |
| `SizeEstimator.cs` | 體型估測（虛擬端）：量測側面魚的投影框寬與深度，連同真值送後端算體長體重 | Simulated-side size estimator: measures side-view fish box widths and depths and sends them with ground truth to the backend |
| `Wheel.cs` | 增氧機水車輪旋轉 | Aerator paddle-wheel rotation |
| `YoloDatasetCapture.cs` | YOLO 合成訓練資料擷取：自動拍攝並產生 YOLO 格式標註 | Synthetic YOLO dataset capture: renders frames and writes YOLO-format labels automatically |
| `YoloDetectionOverlay.cs` | YOLO 偵測疊層：每秒把畫面送後端 YOLOv8 偵測，畫出框與標籤（彩色＝列入量測、灰框＝不列入），框跟著魚移動 | YOLO detection overlay: sends a frame to the backend every second and draws boxes/labels (colour = measured, grey = excluded) that follow the fish |
| `generatorpower.cs` | 發電機→電纜→水車增氧機的通電效果（啟動、震動、指示燈、引擎聲、電流光點、儀表） | Generator → cable → paddle-wheel aerator power effects (start-up, vibration, lamps, sound, current particles, meters) |
| `WaterAeratorLink.cs` | 水質連動增氧機：增氧機一直運轉不停機（常態 60%）；每 5 秒讀後端水質，溶氧低於 5 mg/L 加到全速、回升到 5.5 以上回到常態（H 切換自動調整） | Water-quality → aerator link: always running; boosts to full power when dissolved oxygen is low |
