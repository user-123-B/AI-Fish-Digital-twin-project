"""AI Fish 專案路徑（所有程式共用；不管從哪個資料夾執行都找得到檔案）

AI_Fish_完整系統/
├─ 1_dashboard/      網頁儀表板
├─ 2_backend/        後端 + 共用模組（本檔）
├─ 3_tools/          資料集 / 訓練 / 評估工具
├─ 4_unity_scripts/  Unity 端 C# 腳本（備份，實際掛在 Unity 專案）
├─ 5_models/         YOLO 權重 best_sim.pt / best_real.pt / yolov8n.pt
├─ 6_datasets/       RoboflowFish（真實端）、YoloDataset（虛擬端）、reference（文獻 CSV）
└─ 7_runtime/        執行時自動產生：資料庫、真實端圖庫、虛擬端畫面
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / '2_backend'
MODELS = ROOT / '5_models'
DATASETS = ROOT / '6_datasets'
REAL_DATA = DATASETS / 'RoboflowFish'
SIM_DATA = DATASETS / 'YoloDataset'
REFERENCE = DATASETS / 'reference'
RUNTIME = ROOT / '7_runtime'
DB_PATH = RUNTIME / 'fish_ecosystem.db'
REAL_GALLERY = RUNTIME / 'real_gallery'
SIM_FRAMES = RUNTIME / 'sim_frames'
BASE_WEIGHTS = MODELS / 'yolov8n.pt'

for _d in (MODELS, RUNTIME, REAL_GALLERY, SIM_FRAMES):
    _d.mkdir(parents=True, exist_ok=True)
