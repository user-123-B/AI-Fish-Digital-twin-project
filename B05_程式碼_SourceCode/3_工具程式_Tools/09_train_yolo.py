# ============================================================================
# 檔案 File：09_train_yolo.py
# 中文：YOLOv8 訓練（本機）：虛擬端用 Unity 合成資料、真實端用 Roboflow 真魚資料集，訓練出 best_sim.pt／best_real.pt
# English: Local YOLOv8 training for the simulated (Unity) and real (Roboflow) datasets, producing best_sim.pt / best_real.pt
# 執行／位置 Usage：python 3_工具程式_Tools/09_train_yolo.py --track sim|real
# ============================================================================
"""
AI Fish - YOLOv8 微調（兩軌訓練：合成軌 / 真實軌）

  合成軌：Unity 08_YoloDatasetCapture 產出的 虛擬端資料集_SimTilapia/（images/ + labels/）
          → 自動切分 train/val、生成 data.yaml → 輸出 models/best_sim.pt
  真實軌：Roboflow 匯出的 YOLOv8 資料集（直接給它的 data.yaml）
          → 輸出 models/best_real.pt

用法：
  pip install ultralytics
  # 合成軌（Unity 截圖）
  python 09_train_yolo.py --data 虛擬端資料集_SimTilapia --track sim --epochs 80
  # 真實軌（Roboflow 匯出資料夾裡的 data.yaml）
  python 09_train_yolo.py --data 真實端資料集_RealTilapia/data.yaml --track real --epochs 60

  # 沒 GPU 也能跑（較慢，建議改用 Colab：10_train_yolo_colab.ipynb）
  python 09_train_yolo.py --data 虛擬端資料集_SimTilapia --track sim --epochs 30 --device cpu

輸出：
  models/best_sim.pt  或  models/best_real.pt   ← 後端會自動載入
  runs/detect/fish_<track>/                     ← 訓練曲線、混淆矩陣、PR 曲線（放報告）
"""

import argparse
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "2_後端_Backend"))
import paths as P
import random
import shutil
from pathlib import Path

CLASSES = ['Black_Tilapia', 'Red_Tilapia']   # 與 Unity classes.txt 一致（後端 species_of 不分大小寫）


def split_dataset(src_dir: Path, val_ratio=0.2, seed=42):
    """把 images/ + labels/ 切成 train/val，回傳整理好的資料夾路徑"""
    images = sorted((src_dir / 'images').glob('*.jpg'))
    if not images:
        raise SystemExit(f"[錯誤] {src_dir}/images 沒有 .jpg，請先用 Unity 08_YoloDatasetCapture 產出資料")

    random.seed(seed)
    random.shuffle(images)
    n_val = max(1, int(len(images) * val_ratio))
    val_set = set(images[:n_val])

    out = src_dir / '_split'
    for split in ['train', 'val']:
        (out / split / 'images').mkdir(parents=True, exist_ok=True)
        (out / split / 'labels').mkdir(parents=True, exist_ok=True)

    n_train = 0
    for img in images:
        split = 'val' if img in val_set else 'train'
        lbl = src_dir / 'labels' / (img.stem + '.txt')
        shutil.copy(img, out / split / 'images' / img.name)
        if lbl.exists():
            shutil.copy(lbl, out / split / 'labels' / lbl.name)
        if split == 'train':
            n_train += 1

    print(f"[OK] 資料切分：train {n_train} 張 / val {n_val} 張（共 {len(images)}）")
    return out


def write_data_yaml(split_dir: Path):
    yaml_path = split_dir / 'data.yaml'
    content = (
        f"path: {split_dir.resolve()}\n"
        f"train: train/images\n"
        f"val: val/images\n"
        f"nc: {len(CLASSES)}\n"
        f"names: {CLASSES}\n"
    )
    yaml_path.write_text(content, encoding='utf-8')
    print(f"[OK] data.yaml 已生成 → {yaml_path}")
    return yaml_path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', default=str(P.SIM_DATA),
                    help='Unity 產出的資料夾，或 Roboflow 的 data.yaml 路徑')
    ap.add_argument('--track', choices=['sim', 'real'], default=None,
                    help='sim=合成軌、real=真實軌（預設：給 .yaml 視為 real，給資料夾視為 sim）')
    ap.add_argument('--base', default=str(P.BASE_WEIGHTS), help='微調起點權重')
    ap.add_argument('--epochs', type=int, default=80)
    ap.add_argument('--imgsz', type=int, default=640)
    ap.add_argument('--batch', type=int, default=16)
    ap.add_argument('--device', default=None, help="'cpu' 或 GPU 編號如 '0'；預設自動")
    args = ap.parse_args()

    src = Path(args.data)
    if not src.exists():
        raise SystemExit(f"[錯誤] 找不到 {src}")

    if src.suffix.lower() in ('.yaml', '.yml'):
        data_yaml = src                       # Roboflow 已切好 train/valid/test
        track = args.track or 'real'
    else:
        data_yaml = write_data_yaml(split_dataset(src))
        track = args.track or 'sim'

    try:
        from ultralytics import YOLO
    except ImportError:
        raise SystemExit("[錯誤] 未安裝 ultralytics，請先 pip install ultralytics")

    run_name = f'fish_{track}'
    print(f"\n開始微調（{'合成軌 Unity' if track == 'sim' else '真實軌 Roboflow'}）："
          f"base={args.base}, epochs={args.epochs}, imgsz={args.imgsz}")
    model = YOLO(args.base)
    results = model.train(
        data=str(data_yaml),
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=args.batch,
        device=args.device,
        patience=20,          # 20 epoch 沒進步就早停
        plots=True,           # 自動產混淆矩陣、PR 曲線
        name=run_name,
        exist_ok=True,
    )

    # 複製最佳權重到 models/，後端自動載入
    best = Path(results.save_dir) / 'weights' / 'best.pt'
    dst = P.MODELS / f'best_{track}.pt'
    shutil.copy(best, dst)

    print("\n[評估] 在驗證集上測 mAP/Precision/Recall ...")
    metrics = YOLO(str(dst)).val(data=str(data_yaml), verbose=False)
    print("\n" + "=" * 50)
    print(f"YOLOv8 微調結果（{track} 軌）")
    print("=" * 50)
    print(f"  mAP@0.5      : {metrics.box.map50:.4f}")
    print(f"  mAP@0.5:0.95 : {metrics.box.map:.4f}")
    print(f"  Precision    : {metrics.box.mp:.4f}")
    print(f"  Recall       : {metrics.box.mr:.4f}")
    print("=" * 50)
    print(f"權重：{dst}（後端重啟後自動使用）")
    print(f"圖表：{results.save_dir}（混淆矩陣、PR 曲線、val 預測圖）")
    print("\n下一步：兩軌都訓練完後，跑 13_real_fish_eval.py 產生跨域 2×2 對照與真實端圖庫。")


if __name__ == "__main__":
    main()
