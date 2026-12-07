# ============================================================================
# 檔案 File：paths.py
# 中文：專案路徑設定：所有程式共用的資料夾位置（改資料夾名稱只要改這裡）
# English: Project path settings shared by every script (change folder names here only)
# 執行／位置 Usage：被其他程式 import paths as P 使用
# ============================================================================
"""AI Fish 專案路徑（所有程式共用；不管從哪個資料夾執行都找得到檔案）

AI_Fish_完整系統/
├─ 1_儀表板_Dashboard/      網頁儀表板
├─ 2_後端_Backend/        後端 + 共用模組（本檔）
├─ 3_工具程式_Tools/          資料集 / 訓練 / 評估工具
├─ 4_Unity腳本_UnityScripts/  Unity 端 C# 腳本（備份，實際掛在 Unity 專案）
├─ 5_模型權重_Models/         YOLO 權重 best_sim.pt / best_real.pt / yolov8n.pt
├─ 6_資料集_Datasets/       真實端資料集_RealTilapia（真實端）、虛擬端資料集_SimTilapia（虛擬端）、參考資料_Reference（文獻 CSV）
└─ 7_執行資料_Runtime/        執行時自動產生：資料庫、真實端圖庫、虛擬端畫面
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / '2_後端_Backend'
MODELS = ROOT / '5_模型權重_Models'
DATASETS = ROOT / '6_資料集_Datasets'
REAL_DATA = DATASETS / '真實端資料集_RealTilapia'
SIM_DATA = DATASETS / '虛擬端資料集_SimTilapia'
REFERENCE = DATASETS / '參考資料_Reference'
RUNTIME = ROOT / '7_執行資料_Runtime'
DB_PATH = RUNTIME / 'fish_ecosystem.db'
REAL_GALLERY = RUNTIME / 'real_gallery'
SIM_FRAMES = RUNTIME / 'sim_frames'
BASE_WEIGHTS = MODELS / 'yolov8n.pt'

for _d in (MODELS, RUNTIME, REAL_GALLERY, SIM_FRAMES):
    _d.mkdir(parents=True, exist_ok=True)
