# ============================================================================
# 檔案 File：18_build_real_dataset.py
# 中文：建立真實端資料集：只收真的黑／紅吳郭魚，統一類別為 Black_Tilapia／Red_Tilapia，切分 train／valid／test
# English: Builds the real dataset: keeps only black/red tilapia, unifies classes to Black_Tilapia / Red_Tilapia, and splits train/valid/test
# 執行／位置 Usage：真實端下載資料集_DownloadDataset.bat
# ============================================================================
"""
AI Fish - 建立真實端資料集（只收真的吳郭魚，黑 / 紅兩種，類別 Black_Tilapia / Red_Tilapia）→ 6_資料集_Datasets/真實端資料集_RealTilapia

類別（size_estimator.CLASS_NAMES）：
  0  Black_Tilapia   Oreochromis niloticus                 黑色吳郭魚（尼羅吳郭魚）
  1  Red_Tilapia     Oreochromis mossambicus x niloticus   紅色吳郭魚（台灣鯛紅色品系，莫三比克×尼羅雜交）
  ※ 舊版 best_real.pt 內部類別為學名，後端載入時自動對應成 Black_Tilapia / Red_Tilapia

來源（全部是 Roboflow Universe 公開資料集，類別本身就是吳郭魚；混有其他魚種的資料集一律不用）：
  tesis      tesis-3wn8r/tesis-ry0xn             水中・清水池底的尼羅吳郭魚群（黑）          隨機取不重複原圖
  tank52     tilapia-52hng/tilapia-2-pjo6c        水中・養殖水槽側拍，紅、黑吳郭魚混養         單一類別 Tilapia →
                                                  依魚身顏色（相對水色的紅度）分黑/紅；顏色不明確的整張不收
  redpond    fyp-1zfva/red-tilapia-detection      紅吳郭魚：只收人工逐張挑過的「水中」照片（池中、水族箱）
  tankclose  tilapia-monitoring/tilapia-detection 水族箱近拍：只收人工挑過的黑色尼羅吳郭魚（只用於訓練）
  ijui       舊版真實端資料集（原名 RoboflowFish；flook/ijui 篩過的單尾整條魚，黑/紅）  只用於訓練，增加魚種外觀多樣性

Roboflow 匯出常有 3 倍擴增（同一張原圖旋轉/翻轉），以「原檔名 .rf. 之前」去重，取黑邊最少的版本。
水中來源依 7:2:1 分 train / valid / test（同一原圖不會跨 split）；圖庫只從 valid / test 挑。

用法：python 3_工具程式_Tools/18_build_real_dataset.py [--cand-dir 6_資料集_Datasets/_candidates] [--out 6_資料集_Datasets/真實端資料集_RealTilapia]
"""
import argparse
import random
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / '2_後端_Backend'))
import paths as P
import size_estimator as se

# 人工逐張檢視後挑出的影像（依 uniq 排序後的索引；排序方式見 unique_images）
REDPOND_PICK = [31, 105, 107, 108, 109, 114, 116, 117, 118, 121, 129, 130, 131, 148, 168, 169, 170,
                174, 176, 184, 185, 186, 188, 189, 262]
REDPOND_AS_BLACK = [241]          # 這張其實是黑色尼羅吳郭魚（原資料集誤標成紅）
TANKCLOSE_BLACK = [4, 6, 7, 8, 9, 11, 12, 13, 15, 16, 20, 22, 24, 27, 28, 29, 30, 31, 34, 36, 42, 44,
                   45, 46, 49, 52, 53, 55, 56, 57, 58, 59, 60, 61, 64, 65, 73, 74]
RED_T, BLACK_T = 10.0, 3.0         # tank52 紅度門檻：≥10 紅、≤3 黑、中間不明確
TESIS_N = 200
TESIS_EXTRA_TEST = 300       # 另外再取「沒參與訓練」的水中黑魚群原圖放 test（只供評估與圖庫，不影響訓練集）


def find_dir(cand: Path, *names):
    for n in names:
        for d in [cand / n] + list(cand.glob(f'*{n}*')):
            if d.is_dir():
                return d
    return None


def border_frac(img):
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY); h, w = g.shape
    m = np.zeros_like(g, bool); m[:h // 10] = m[-h // 10:] = True; m[:, :w // 10] = m[:, -w // 10:] = True
    return float((g[m] < 8).mean())


def label_of(img: Path):
    return img.parent.parent / 'labels' / (img.stem + '.txt')


def unique_images(d: Path, score=True):
    """去除 Roboflow 擴增副本：同一原圖只留黑邊最少的版本；回傳依原檔名排序的清單"""
    items = {}
    for sp in ('train', 'valid', 'test'):
        for f in sorted((d / sp / 'images').glob('*')):
            base = f.name.split('.rf.')[0]
            bf = border_frac(cv2.imread(str(f))) if score else 0.0
            if base not in items or bf < items[base][1]:
                items[base] = (f, bf)
    return [items[k][0] for k in sorted(items)]


def read_boxes(lbl: Path):
    out = []
    if lbl.exists():
        for line in lbl.read_text().strip().splitlines():
            v = line.split()
            if len(v) == 5:
                out.append([float(x) for x in v[1:]])
    return out


def redness(img, box):
    """魚框中央區域相對水色的紅度：(R−B)_魚 − (R−B)_整張中位數"""
    h, w = img.shape[:2]
    cx, cy, bw, bh = box
    x1, y1, x2, y2 = int((cx - bw / 4) * w), int((cy - bh / 4) * h), int((cx + bw / 4) * w), int((cy + bh / 4) * h)
    roi = img[max(0, y1):max(y1 + 1, y2), max(0, x1):max(x1 + 1, x2)].reshape(-1, 3).astype(float)
    bg = np.median(img.reshape(-1, 3), axis=0)
    b, g, r = roi.mean(0)
    return (r - b) - (bg[2] - bg[0])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cand-dir', default=str(P.DATASETS / '_candidates'))
    ap.add_argument('--old', default=str(P.DATASETS / '_old_真實端資料集_RealTilapia'), help='舊版 真實端資料集_RealTilapia（ijui 黑/紅）')
    ap.add_argument('--out', default=str(P.REAL_DATA))
    a = ap.parse_args()
    cand, out = Path(a.cand_dir), Path(a.out)
    random.seed(42)
    samples = []          # (source, img_path, [(cls, cx, cy, w, h)], split or None)

    extra = []
    d = find_dir(cand, 'tesis-3wn8r__tesis-ry0xn', 'tesis')
    if d:
        imgs = unique_images(d, score=False)
        random.shuffle(imgs)
        n = 0
        for f in imgs:
            bx = read_boxes(label_of(f))
            if 1 <= len(bx) <= 20:
                samples.append(('tesis', f, [(0, *b) for b in bx], None)); n += 1
            if n >= TESIS_N:
                break
        extra = []
        for f in imgs[imgs.index(f) + 1:]:
            bx = read_boxes(label_of(f))
            if 1 <= len(bx) <= 20:
                extra.append(('tesis', f, [(0, *b) for b in bx], 'test'))
            if len(extra) >= TESIS_EXTRA_TEST:
                break
        print(f'[tesis] 黑色吳郭魚水中群游 {n} 張 + 只供測試 {len(extra)} 張')

    d = find_dir(cand, 'tilapia-52hng__tilapia-2-pjo6c')
    if d:
        n = amb = 0
        for f in unique_images(d):
            bx = read_boxes(label_of(f))
            img = cv2.imread(str(f))
            labs = []
            for b in bx:
                s = redness(img, b)
                labs.append(1 if s >= RED_T else (0 if s <= BLACK_T else None))
            if not bx or None in labs:
                amb += 1; continue
            samples.append(('tank52', f, [(c, *b) for c, b in zip(labs, bx)], None)); n += 1
        print(f'[tank52] 水槽紅/黑混養 {n} 張（顏色不明確略過 {amb} 張）')

    d = find_dir(cand, 'fyp-1zfva__red-tilapia-detection')
    if d:
        u = unique_images(d)
        for i in REDPOND_PICK + REDPOND_AS_BLACK:
            c = 0 if i in REDPOND_AS_BLACK else 1
            samples.append(('redpond', u[i], [(c, *b) for b in read_boxes(label_of(u[i]))], None))
        print(f'[redpond] 水中紅吳郭魚 {len(REDPOND_PICK)} 張 + 黑 {len(REDPOND_AS_BLACK)} 張')

    d = find_dir(cand, 'tilapia-monitoring__tilapia-detection')
    if d:
        u = unique_images(d)
        for i in TANKCLOSE_BLACK:
            samples.append(('tankclose', u[i], [(0, *b) for b in read_boxes(label_of(u[i]))], 'train'))
        print(f'[tankclose] 水族箱近拍黑色吳郭魚 {len(TANKCLOSE_BLACK)} 張（只用於訓練）')

    old = Path(a.old)
    if old.exists():
        n = 0
        for sp, dst in (('train', 'train'), ('valid', 'train'), ('test', 'train')):
            for f in sorted((old / sp / 'images').glob('*')):
                bx = []
                for line in label_of(f).read_text().strip().splitlines() if label_of(f).exists() else []:
                    v = line.split()
                    if len(v) == 5:
                        bx.append((int(v[0]), *map(float, v[1:])))
                if bx:
                    samples.append(('ijui', f, bx, dst)); n += 1
        print(f'[ijui] 舊版單尾整條魚（黑/紅）{n} 張（只用於訓練）')

    # 分 split（水中來源 7:2:1；額外測試圖固定在 test，不改變訓練集）
    by_src = {}
    for s in samples:
        by_src.setdefault(s[0], []).append(s)
    final = []
    for src, lst in by_src.items():
        random.shuffle(lst)
        n = len(lst)
        for i, (s_, f, bx, sp) in enumerate(lst):
            if sp is None:
                sp = 'train' if i < n * 0.7 else ('valid' if i < n * 0.9 else 'test')
            final.append((s_, f, bx, sp))
    final += extra

    if out.exists():
        shutil.rmtree(out)
    cnt = {}
    for src, f, bx, sp in final:
        (out / sp / 'images').mkdir(parents=True, exist_ok=True)
        (out / sp / 'labels').mkdir(parents=True, exist_ok=True)
        name = f'{src}__{f.stem.split(".rf.")[0][:60]}'
        img = cv2.imread(str(f))
        if max(img.shape[:2]) > 1280:
            k = 1280 / max(img.shape[:2])
            img = cv2.resize(img, (int(img.shape[1] * k), int(img.shape[0] * k)), interpolation=cv2.INTER_AREA)
        cv2.imwrite(str(out / sp / 'images' / f'{name}.jpg'), img, [cv2.IMWRITE_JPEG_QUALITY, 92])
        (out / sp / 'labels' / f'{name}.txt').write_text(
            '\n'.join(f'{c} {x:.6f} {y:.6f} {w:.6f} {h:.6f}' for c, x, y, w, h in bx) + '\n')
        for c, *_ in bx:
            cnt[(sp, c)] = cnt.get((sp, c), 0) + 1
    names = se.CLASS_NAMES
    (out / 'data.yaml').write_text(
        f"path: {out.resolve()}\ntrain: train/images\nval: valid/images\ntest: test/images\n"
        f"nc: 2\nnames:\n- {names[0]}\n- {names[1]}\n", encoding='utf-8')
    for sp in ('train', 'valid', 'test'):
        ni = len(list((out / sp / 'images').glob('*')))
        print(f'  {sp:5s} {ni:4d} 張　黑 {cnt.get((sp, 0), 0):4d} 框　紅 {cnt.get((sp, 1), 0):4d} 框')
    print(f'[OK] → {out}（類別：{names}）')


if __name__ == '__main__':
    main()
