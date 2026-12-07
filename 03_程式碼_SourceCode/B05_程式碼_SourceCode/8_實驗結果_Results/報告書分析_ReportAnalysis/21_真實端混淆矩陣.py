# ============================================================================
# 檔案 File：21_真實端混淆矩陣.py
# 中文：真實端混淆矩陣：用 best_real.pt 對 178 張測試影像推論並畫混淆矩陣
# English: Real-side confusion matrix on the 178 test images using best_real.pt
# 執行／位置 Usage：python 8_實驗結果_Results/報告書分析_ReportAnalysis/21_真實端混淆矩陣.py
# ============================================================================
"""
真實端模型評估（報告書 5.5.2 與混淆矩陣圖）
-----------------------------------------------------------
以 5_模型權重_Models/best_real.pt 對 6_資料集_Datasets/真實端資料集_RealTilapia/test（178 張）逐張推論，
預測框與標註框 IoU ≥ 0.5 視為配對，統計混淆矩陣（黑色／紅色吳郭魚／背景），
並列出不同信心度門檻下的精確率、召回率、F1 與平均 IoU。結果寫到「真實端評估結果.txt」。

需要 ultralytics（與後端相同環境）。執行方式（在 AI_Fish_完整系統 資料夾中）：
    python 8_實驗結果_Results\\報告書分析_ReportAnalysis\\21_真實端混淆矩陣.py
"""
import sys as _sys
try: _sys.stdout.reconfigure(encoding="utf-8")
except Exception: pass
import glob, json
from pathlib import Path
from ultralytics import YOLO

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
model = YOLO(str(ROOT / '5_模型權重_Models' / 'best_real.pt'))
imgs = sorted(glob.glob(str(ROOT / '6_資料集_Datasets' / '真實端資料集_RealTilapia' / 'test' / 'images' / '*.jpg')))

def iou(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0, min(a[3], b[3]) - max(a[1], b[1])); i = ix * iy
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i
    return i / u if u else 0

data = []
for f in imgs:
    r = model(f, conf=0.05, verbose=False)[0]; h, w = r.orig_shape
    preds = [(b.xyxy[0].tolist(), int(b.cls[0]), float(b.conf[0])) for b in r.boxes]
    gts = []
    lab = Path(f).parent.parent / 'labels' / (Path(f).stem + '.txt')
    for l in open(lab, encoding='utf-8'):
        c, x, y, bw, bh = map(float, l.split())
        gts.append(([(x - bw / 2) * w, (y - bh / 2) * h, (x + bw / 2) * w, (y + bh / 2) * h], int(c)))
    data.append((preds, gts))

def evaluate(th):
    cm = [[0] * 3 for _ in range(3)]; ious = []            # 列 = 真實（黑、紅、背景）；欄 = 預測（黑、紅、背景）
    for preds, gts in data:
        used = set()
        for pb, pc, cf in sorted([p for p in preds if p[2] >= th], key=lambda t: -t[2]):
            best, bj = 0, -1
            for j, (gb, gc) in enumerate(gts):
                if j in used: continue
                v = iou(pb, gb)
                if v > best: best, bj = v, j
            if best >= 0.5: used.add(bj); cm[gts[bj][1]][pc] += 1; ious.append(best)
            else: cm[2][pc] += 1
        for j, (gb, gc) in enumerate(gts):
            if j not in used: cm[gc][2] += 1
    tp = cm[0][0] + cm[1][1]; fp = cm[2][0] + cm[2][1] + cm[0][1] + cm[1][0]; fn = cm[0][2] + cm[1][2]
    P = tp / (tp + fp); R = tp / (tp + fn)
    return cm, P, R, 2 * P * R / (P + R), sum(ious) / len(ious)

lines = [f'測試影像 {len(data)} 張；模型 best_real.pt', '門檻, 精確率, 召回率, F1, 平均IoU, 混淆矩陣[真實黑/紅/背景][預測黑/紅/背景]']
for th in (0.25, 0.3, 0.35, 0.4, 0.45, 0.5, 0.6):
    cm, P, R, F, I = evaluate(th)
    lines.append(f'{th}, {P:.3f}, {R:.3f}, {F:.4f}, {I:.3f}, {json.dumps(cm)}')
cm, P, R, F, I = evaluate(0.4)
lines.append(f'報告書採用門檻 0.4：配對成功 {cm[0][0] + cm[1][1]} 框；黑↔紅互判 {cm[0][1] + cm[1][0]}；紅色測試框 {sum(cm[1])}')
print('\n'.join(lines))
(HERE / '真實端評估結果.txt').write_text('\n'.join(lines), encoding='utf-8')
