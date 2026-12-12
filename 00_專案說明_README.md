# 基於 AI 影像辨識之虛擬魚隻體型估測與智慧監測系統（B05）
# AI-based Virtual Fish Size Estimation and Smart Monitoring System

資工 4B 張育嘉、猶韋森｜指導教授：楊泰寧 博士

## 快速開始｜Quick start

1. 第一次使用：雙擊 `安裝套件_Install.bat`（安裝 Python 套件）。
2. 雙擊 `啟動系統_StartSystem.bat`：自動開後端（停掉會自動重啟）並打開儀表板 http://localhost:5000/ 。
3. 打開 Unity 專案「UnderWater project」按 Play：虛擬魚池開始偵測，儀表板與監測站即時顯示。
4. 現場監測站（樹莓派）：見 `9_現場監測站_FieldStation` 與 `0_說明文件_Docs/03_樹莓派監測站操作步驟_PiStationSteps.txt`。

## 資料夾｜Folders

| 資料夾 Folder | 中文說明 | English |
|---|---|---|
| `0_說明文件_Docs` | 完整執行手冊、使用說明、操作步驟、監測站設定與測試清單 | Manuals, user guide, step-by-step instructions |
| `1_儀表板_Dashboard` | 網頁儀表板（Vue 3＋Chart.js，由後端提供） | Web dashboard served by the backend |
| `2_後端_Backend` | Flask 後端、體型估測、批次實驗、水下增強、路徑設定 | Flask backend and core modules |
| `3_工具程式_Tools` | 資料集建立、YOLOv8 訓練、評估、報告產生、QR Code | Dataset, training, evaluation and demo tools |
| `4_Unity腳本_UnityScripts` | Unity C# 腳本備份（實際在 Unity 專案 Assets/Script） | Backup of the Unity C# scripts |
| `5_模型權重_Models` | YOLOv8 權重 best_sim.pt／best_real.pt／yolov8n.pt | YOLOv8 model weights |
| `6_資料集_Datasets` | 真實端資料集、虛擬端合成資料集、體長體重參考資料 | Real and synthetic datasets, references |
| `7_執行資料_Runtime` | 執行時自動產生：資料庫、圖庫、畫面（請保留資料庫） | Auto-generated runtime data (keep the database) |
| `8_實驗結果_Results` | 批次實驗報告（表格、圖）與報告書分析程式 | Batch-experiment reports and report analysis |
| `9_現場監測站_FieldStation` | 樹莓派監測站程式、部署壓縮檔、硬體接線圖、實體照 | Raspberry Pi field station, deployment zip, wiring |
| `10_容器部署_Container` | Docker 映像、Docker Compose、Kubernetes 部署與自動重啟示範（加分項，見該資料夾 00_說明） | Docker / Compose / Kubernetes deployment |
| 桌面 `真實端上傳範例` | 成果展當天真實端上傳用的真魚照片與資料集複本（不在本資料夾，見該資料夾 00_說明） | Demo upload photos (on the Desktop) |
| `11_錄影素材_VideoAssets` | 展示影片的片段、旁白稿、字幕 | Demo-video clips, narration and subtitles |
| `12_報告書工作檔_ReportDrafts` | 報告書、簡報、海報等的工作檔 | Working files of the report, slides and poster |
| `B05_繳交檔案_Submission` | 最終繳交檔案（報告書、簡報、程式碼、海報、DM、影片） | Final submission package |
| `_封存_Archive` | 改版前備份 | Archived previous versions |

## 批次檔｜Launchers

| 檔案 | 中文說明 | English |
|---|---|---|
| `啟動系統_StartSystem.bat` | 一鍵啟動後端與儀表板 | Start backend + dashboard |
| `安裝套件_Install.bat` | 安裝 Python 套件 | Install Python packages |
| `模擬展示_SimDemo.bat` | 沒有 Unity 時的模擬展示 | Demo without Unity |
| `錄影展示_RecordDemo.bat` | 錄影用啟動 | Launcher for recording |
| `遠端觸控展示_RemoteDemo.bat` | 成果展遠端觸控（公開網址＋QR） | Remote touch demo |
| `監測站QR_StationQR.bat` | 產生監測站網頁 QR Code | Station QR code |
| `批次實驗報告_BatchReport.bat` | 產生批次實驗報告 | Batch-experiment report |

## 命名原則｜Naming

- 資料夾與批次檔：中文＋英文。程式檔（.py／.cs）維持英文：Python 模組要被 import、Unity 的 C# 檔名必須等於類別名稱，改名會讓程式無法執行；每個程式檔開頭都有中英對照的用途說明。
- Folders and launchers are bilingual. Code file names stay in English (Python imports and Unity class names); every code file starts with a bilingual header.
