# ============================================================================
# 檔案 File：13_real_fish_eval.py
# 中文：真實端評估：2×2 跨域評估（合成／真實訓練 × 合成／真實測試），並重建儀表板的真實端圖庫與族群參考校正
# English: Real-side evaluation: 2×2 domain-gap test (sim/real training × sim/real testing) and rebuild of the dashboard real-photo gallery with population calibration
# 執行／位置 Usage：python 3_工具程式_Tools/13_real_fish_eval.py（或 真實端重建圖庫_RebuildGallery.bat）
# ============================================================================
"""
AI Fish - 真實端評估 + 跨域對照（Roboflow 真魚 vs Unity 合成）

做兩件事：
  1. 跨域 2×2 評估（寫入 domain_gap 表，Dashboard「跨域對照」分頁顯示）
        合成訓練模型 (best_sim.pt)  × 合成測試集 / 真實測試集
        真實訓練模型 (best_real.pt) × 合成測試集 / 真實測試集
     → 量化 domain gap：合成模型拿到真實影像 mAP 掉多少
     ※ 合成與真實的類別名稱不同（black_tilapia vs 學名），以「class-agnostic（魚 / 非魚）」評估偵測能力
  2. 真實端圖庫（寫入 real_images 表）
        從真實資料集（18_build_real_dataset.py 合併，學名類別）的 test/valid 挑「水中、黑/紅各半」N 張
        → 跑 YOLO → 存偵測框 + 標註框 → 每個資料來源做族群參考校正
        → Dashboard 疊框顯示、即時算 Precision/Recall 與估計體長體重

用法：
  python 13_real_fish_eval.py --real-data 真實端資料集_RealTilapia/data.yaml
  python 13_real_fish_eval.py --real-data 真實端資料集_RealTilapia/data.yaml --sim-data 虛擬端資料集_SimTilapia/_split/data.yaml --gallery 40
  python 13_real_fish_eval.py --real-data 真實端資料集_RealTilapia/data.yaml --skip-val     # 只更新圖庫

前置：
  models/best_sim.pt   ← python 09_train_yolo.py --data 虛擬端資料集_SimTilapia --track sim
  models/best_real.pt  ← python 09_train_yolo.py --data 真實端資料集_RealTilapia/data.yaml --track real
"""

import argparse
import json
import random
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / '2_後端_Backend'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths as P
from _01_database_setup import init_database, DB_PATH
import underwater_enhance as ue

IMG_EXT = {'.jpg', '.jpeg', '.png', '.bmp', '.webp'}
GALLERY = P.REAL_GALLERY


def load_yaml(p: Path):
    import yaml
    return yaml.safe_load(p.read_text(encoding='utf-8'))


def resolve_split_dir(yaml_path: Path, split: str):
    """依 data.yaml 找出某個 split 的 images 資料夾（處理 Roboflow 的 ../train/images 寫法）"""
    data = load_yaml(yaml_path)
    base = Path(data.get('path') or yaml_path.parent)
    if not base.is_absolute():
        base = (yaml_path.parent / base).resolve()
    for key in ([split] if split else []) + ['test', 'val', 'valid']:
        v = data.get(key)
        if not v:
            continue
        v = v[0] if isinstance(v, list) else v
        for cand in (base / v, base / v.lstrip('./').replace('../', '', 1), yaml_path.parent / v.replace('../', '', 1)):
            cand = Path(cand).resolve()
            if cand.exists():
                return key, cand
    raise SystemExit(f"[錯誤] {yaml_path} 找不到 test/val 影像資料夾")


def label_path_for(img: Path):
    """.../images/xxx.jpg → .../labels/xxx.txt（YOLO 慣例）"""
    parts = list(img.parts)
    for i in range(len(parts) - 1, -1, -1):
        if parts[i] == 'images':
            parts[i] = 'labels'
            break
    return Path(*parts).with_suffix('.txt')


def read_gt(lbl: Path, w: int, h: int):
    """讀 YOLO 標註 → 像素座標 [x1,y1,x2,y2]。相容 bbox（5 欄）與 polygon（分割匯出）格式"""
    boxes = []
    if not lbl.exists():
        return boxes
    for line in lbl.read_text().strip().splitlines():
        v = [float(x) for x in line.split()]
        if len(v) == 5:
            _, cx, cy, bw, bh = v
            x1, y1, x2, y2 = (cx - bw / 2) * w, (cy - bh / 2) * h, (cx + bw / 2) * w, (cy + bh / 2) * h
        elif len(v) > 5 and (len(v) - 1) % 2 == 0:
            xs, ys = v[1::2], v[2::2]
            x1, y1, x2, y2 = min(xs) * w, min(ys) * h, max(xs) * w, max(ys) * h
        else:
            continue
        boxes.append([round(x1, 1), round(y1, 1), round(x2, 1), round(y2, 1)])
    return boxes


# ---------------------------------------------------------------- 圖庫品質篩選
# Dashboard 展示用的真魚照片：水中、只有吳郭魚（黑/紅）、沒有人或手或雜物、至少一尾魚身完整入鏡
COCO_REJECT = {0}          # person（手拿魚、人入鏡）；其他非魚物件另以「不在魚身上」判斷
UNDERWATER_SOURCES = ('tesis', 'tank52', 'redpond')     # 18_build_real_dataset.py 定義的水中來源


def source_of(p: Path):
    """合併資料集檔名 = <來源>__<原檔名>"""
    return p.name.split('__')[0] if '__' in p.name else 'roboflow'


def read_cls(lbl: Path):
    if not lbl.exists():
        return []
    return [int(float(l.split()[0])) for l in lbl.read_text().strip().splitlines() if l.strip()]


def _iou(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / u if u > 0 else 0.0


def select_gallery(imgs, limit, underwater_only=True, max_fish=20):
    """回傳通過品質篩選、黑/紅吳郭魚各半、依分數排序的影像清單：
       1. 只取水中來源（UNDERWATER_SOURCES）
       2. 1～max_fish 尾魚；至少一尾魚身完整（框不貼邊）
       3. 黑/紅各半（依整張的多數魚種分組；同一張可同時有黑、紅吳郭魚）
       4. COCO 通用模型偵測到「人」→ 丟；偵測到不在魚身上的其他物件 → 丟
       5. 分數：完整入鏡魚的比例、魚的大小（看得清楚）"""
    import cv2
    from ultralytics import YOLO
    coco = YOLO(str(P.BASE_WEIGHTS)) if P.BASE_WEIGHTS.exists() else None
    scored = {0: [], 1: []}
    stat = {'非水中來源': 0, '魚數不符': 0, '魚身都不完整': 0, '有人或雜物': 0, '通過': 0}
    for p in imgs:
        if underwater_only and source_of(p) not in UNDERWATER_SOURCES:
            stat['非水中來源'] += 1; continue
        lbl = label_path_for(p)
        cls = read_cls(lbl)
        if not (1 <= len(cls) <= max_fish):
            stat['魚數不符'] += 1; continue
        img = cv2.imread(str(p))
        if img is None:
            continue
        h, w = img.shape[:2]
        gts = read_gt(lbl, w, h)
        m = 0.01
        full = [g for g in gts if g[0] > w * m and g[1] > h * m and g[2] < w * (1 - m) and g[3] < h * (1 - m)]
        if not full:
            stat['魚身都不完整'] += 1; continue
        bad = False
        if coco is not None:
            for r in coco(img, conf=0.4, imgsz=480, verbose=False):
                for b in r.boxes:
                    c = int(b.cls[0]); bx = b.xyxy[0].tolist()
                    area = (bx[2] - bx[0]) * (bx[3] - bx[1]) / (w * h)
                    if c in COCO_REJECT or (max(_iou(bx, g) for g in gts) < 0.3 and area > 0.04):
                        bad = True
        if bad:
            stat['有人或雜物'] += 1; continue
        big = max((g[2] - g[0]) * (g[3] - g[1]) for g in full) / (w * h)
        score = len(full) / len(gts) + min(big, 0.25) * 2
        major = 1 if sum(cls) * 2 > len(cls) else 0
        scored[major].append((score, p)); stat['通過'] += 1
    del coco
    import gc; gc.collect()                                              # 釋放通用模型，再載入真實端模型
    print('[圖庫篩選] ' + '、'.join(f'{k} {v}' for k, v in stat.items())
          + f'（黑 {len(scored[0])}、紅 {len(scored[1])}）')
    for k in (0, 1):
        scored[k].sort(key=lambda t: -t[0])
    # 依分數排序的候選（黑、紅分開）；實際收幾張由 main 依「標註完整度」逐張決定
    return [p for _, p in scored[0]], [p for _, p in scored[1]]


def auto_calibrate(conn, target_cm=None):
    """族群參考校正（與後端 /api/real-calib {auto:true} 相同）：
    每個資料來源把偵測到的魚身長中位數對齊養殖吳郭魚參考體長，反推等效機位深度"""
    import statistics
    import size_estimator as se
    target_cm = target_cm or se.REF_MEDIAN_CM
    rows = dict(conn.execute("SELECT key, value FROM settings").fetchall())
    fov = float(rows.get('real_fov_h', 60))
    by = {}
    for src, sw, dj in conn.execute("SELECT COALESCE(source, origin), COALESCE(src_w, img_w), detections "
                                    "FROM real_images WHERE origin='roboflow'"):
        f_px = se.focal_length_px(sw, fov)
        for d in json.loads(dj or '[]'):
            x1, y1, x2, y2 = d['bbox']
            by.setdefault(src, []).append(se.body_length_px(x2 - x1, y2 - y1) / f_px)
    for src, r in by.items():
        if len(r) < 3:
            continue
        depth = round(target_cm / 100.0 / statistics.median(r), 4)
        conn.execute("""INSERT OR REPLACE INTO real_calib (source, depth_m, fov_h, method, note, updated)
                        VALUES (?,?,?,?,?,?)""", (src, depth, fov, 'auto_ref',
                     f'族群參考校正：中位體長對齊 {target_cm} cm（n={len(r)}）', datetime.now().timestamp()))
        print(f"  [校正] {src}: 等效深度 {depth} m（n={len(r)}）")
    conn.commit()


def eval_cell(model_path, yaml_path, split):
    from ultralytics import YOLO
    m = YOLO(str(model_path)).val(data=str(yaml_path), split=split, single_cls=True,
                                  plots=False, verbose=False)
    n = int(getattr(m, 'seen', 0) or 0)
    return {'precision': float(m.box.mp), 'recall': float(m.box.mr),
            'map50': float(m.box.map50), 'map50_95': float(m.box.map), 'n_images': n}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--real-data', default=str(P.REAL_DATA / 'data.yaml'), help='Roboflow 真實端 data.yaml')
    ap.add_argument('--sim-data', default=str(P.SIM_DATA / '_split' / 'data.yaml'), help='Unity 合成資料 data.yaml（09 自動產生）')
    ap.add_argument('--sim-model', default=str(P.MODELS / 'best_sim.pt'))
    ap.add_argument('--real-model', default=str(P.MODELS / 'best_real.pt'))
    ap.add_argument('--split', default='test', help='真實資料用哪個 split 測試（找不到會退回 val/valid）')
    ap.add_argument('--gallery', type=int, default=60, help='圖庫最多幾張真魚影像（只收通過品質篩選的）')
    ap.add_argument('--gallery-splits', default='test,val',
                    help='圖庫從哪些 split 抽圖（逗號分隔；都是沒參與訓練的影像）')
    ap.add_argument('--conf', type=float, default=0.4,
                    help='圖庫偵測信心門檻（0.4：測試集 P=0.84、R=0.80，與後端 REAL_CONF 相同）')
    ap.add_argument('--no-crop', action='store_true', help='圖庫不裁切（保留原圖背景）')
    ap.add_argument('--no-quality', action='store_true', help='圖庫不做品質篩選（水中、魚身完整、無人或雜物）')
    ap.add_argument('--all-sources', action='store_true', help='圖庫也收非水中來源')
    ap.add_argument('--skip-val', action='store_true', help='不跑 2×2 評估，只更新圖庫')
    ap.add_argument('--no-calib', action='store_true', help='圖庫更新後不重做族群參考校正')
    ap.add_argument('--enhance', choices=['off', 'auto', 'color', 'full'], default=None,
                    help='圖庫偵測前的水下增強（預設用 Dashboard 的真實端設定，沒設定則 auto）')
    args = ap.parse_args()

    from ultralytics import YOLO
    init_database()
    real_yaml = Path(args.real_data)
    sim_yaml = Path(args.sim_data)
    if not sim_yaml.exists() and not args.skip_val and (P.SIM_DATA / 'images').exists():
        # 合成測試集：用 09_train_yolo.py 同一套切分（seed 42）重建 虛擬端資料集_SimTilapia/_split，與訓練時的 val 相同
        import importlib
        t09 = importlib.import_module('09_train_yolo')
        sim_yaml = t09.write_data_yaml(t09.split_dataset(P.SIM_DATA))
    sim_model, real_model = Path(args.sim_model), Path(args.real_model)
    if not real_yaml.exists():
        raise SystemExit(f"[錯誤] 找不到 {real_yaml}（請先從 Roboflow 匯出 YOLOv8 格式）")

    real_split, real_img_dir = resolve_split_dir(real_yaml, args.split)
    print(f"[真實端] 測試影像：{real_img_dir}（split={real_split}）")

    # ---------- 1. 跨域 2×2 ----------
    if not args.skip_val:
        models = [(d, p) for d, p in (('sim', sim_model), ('real', real_model)) if p.exists()]
        tests = [('real', real_yaml, real_split)]
        if sim_yaml.exists():
            tests.insert(0, ('sim', sim_yaml, 'val'))
        else:
            print(f"[提醒] 找不到 {sim_yaml}，略過「合成測試集」那一欄")
        if not models:
            print("[提醒] models/ 下沒有 best_sim.pt / best_real.pt，略過 2×2 評估（先跑 09_train_yolo.py）")

        conn = sqlite3.connect(DB_PATH)
        table = []
        for tr, mp in models:
            for te, yp, sp in tests:
                print(f"  評估 {tr} 訓練 → {te} 測試 ...", flush=True)
                r = eval_cell(mp, yp, sp)
                conn.execute("""INSERT INTO domain_gap (timestamp, train_domain, test_domain, model,
                                precision, recall, map50, map50_95, n_images) VALUES (?,?,?,?,?,?,?,?,?)""",
                             (datetime.now().timestamp(), tr, te, mp.name, r['precision'], r['recall'],
                              r['map50'], r['map50_95'], r['n_images']))
                table.append((tr, te, r))
        conn.commit(); conn.close()

        if table:
            name = {'sim': '合成(Unity)', 'real': '真實(Roboflow)'}
            print("\n" + "=" * 64)
            print("跨域評估（class-agnostic）— 可直接放報告")
            print("=" * 64)
            print(f"{'訓練資料':<14}{'測試資料':<16}{'mAP@0.5':>9}{'mAP@.5:.95':>12}{'P':>7}{'R':>7}")
            for tr, te, r in table:
                print(f"{name[tr]:<12}{name[te]:<14}{r['map50']:>9.3f}{r['map50_95']:>12.3f}"
                      f"{r['precision']:>7.3f}{r['recall']:>7.3f}")
            d = {(a, b): r for a, b, r in table}
            if ('sim', 'sim') in d and ('sim', 'real') in d and d[('sim', 'sim')]['map50'] > 0:
                a, b = d[('sim', 'sim')]['map50'], d[('sim', 'real')]['map50']
                print(f"\nDomain gap：合成模型 mAP@0.5 從 {a:.3f}（合成）→ {b:.3f}（真實），"
                      f"下降 {(a - b) / a * 100:.1f}%")
            print("=" * 64)

    # ---------- 2. 真實端圖庫 ----------
    gal_model = real_model if real_model.exists() else (sim_model if sim_model.exists() else P.BASE_WEIGHTS)
    mode = args.enhance
    if mode is None:
        c = sqlite3.connect(DB_PATH)
        row = c.execute("SELECT value FROM settings WHERE key='enhance_real'").fetchone()
        c.close()
        mode = row[0] if row else 'auto'
    print(f"\n[圖庫] 用 {gal_model} 偵測（水下增強：{mode}），抽 {args.gallery} 張 ...")
    imgs = []
    for sp in [x.strip() for x in args.gallery_splits.split(',') if x.strip()]:
        try:
            _, d = resolve_split_dir(real_yaml, sp)
        except SystemExit:
            continue
        imgs += sorted(p for p in d.iterdir() if p.suffix.lower() in IMG_EXT)
    imgs = sorted(set(imgs)) or sorted(p for p in real_img_dir.iterdir() if p.suffix.lower() in IMG_EXT)
    import cv2
    if args.no_quality:
        random.seed(7)
        pick = random.sample(imgs, len(imgs))
    else:
        cand_b, cand_r = select_gallery(imgs, args.gallery, underwater_only=not args.all_sources)
        # 黑紅交錯排；紅的不夠就由黑補滿
        pick = [x for pair in zip(cand_b, cand_r) for x in pair] + cand_b[len(cand_r):] + cand_r[len(cand_b):]
    model = YOLO(str(gal_model))

    # 先寫到暫存資料夾、暫存 origin，全部成功才替換舊圖庫（中途當掉不會留下壞掉的圖庫）
    final_dir, out_dir = GALLERY / 'roboflow', GALLERY / '_roboflow_new'
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("DELETE FROM real_images WHERE origin='roboflow_new'")
    conn.commit()

    n_det = n_gt = n_enh = n_incomplete = 0
    quota = {0: args.gallery - args.gallery // 2, 1: args.gallery // 2}   # 黑 / 紅 各半
    taken = {0: 0, 1: 0}
    n_red_avail = sum(1 for q in pick if (sum(read_cls(label_path_for(q))) * 2 > len(read_cls(label_path_for(q)))))
    if n_red_avail < quota[1]:                       # 紅的候選不夠 → 名額給黑
        quota[0] += quota[1] - n_red_avail; quota[1] = n_red_avail
    for p in pick:
        if sum(taken.values()) >= args.gallery:
            break
        cls_ = read_cls(label_path_for(p))
        major = 1 if cls_ and sum(cls_) * 2 > len(cls_) else 0
        if taken[major] >= quota[major]:
            continue
        img = cv2.imread(str(p))
        if img is None:
            continue
        if max(img.shape[:2]) > 1280:                    # 圖庫展示不需要超大解析度，統一縮到最長邊 1280
            k = 1280 / max(img.shape[:2])
            img = cv2.resize(img, (int(img.shape[1] * k), int(img.shape[0] * k)), interpolation=cv2.INTER_AREA)
        h, w = img.shape[:2]
        dets = []
        gts = read_gt(label_path_for(p), w, h)
        crop = not args.no_crop and len(gts) == 1
        if not crop:
            det_img, enh = ue.enhance(img, mode)          # 水下增強只給 YOLO，框畫回原圖
            n_enh += bool(enh.get('applied'))
            for r in model(det_img, conf=args.conf, verbose=False):
                for b in r.boxes:
                    x1, y1, x2, y2 = [round(v, 1) for v in b.xyxy[0].tolist()]
                    c = int(b.cls[0])
                    dets.append({'bbox': [x1, y1, x2, y2], 'conf': round(b.conf[0].item(), 3),
                                 'cls': c, 'name': r.names.get(c, str(c))})
        src_w = w
        fname = f"{p.parent.parent.name}_{p.name}"          # 加上 split 名稱，避免 test / valid 同名覆蓋
        source = source_of(p)
        if crop:
            # 裁切到魚身周圍（四邊留 18% 魚框大小）：去掉秤、手、人等背景，只留整條魚身
            x1, y1, x2, y2 = gts[0]
            mx, my = (x2 - x1) * 0.30, (y2 - y1) * 0.45
            cx1, cy1 = int(max(0, x1 - mx)), int(max(0, y1 - my))
            cx2, cy2 = int(min(w, x2 + mx)), int(min(h, y2 + my))
            img = img[cy1:cy2, cx1:cx2]
            sh = lambda bb: [round(bb[0] - cx1, 1), round(bb[1] - cy1, 1), round(bb[2] - cx1, 1), round(bb[3] - cy1, 1)]
            gts = [sh(g) for g in gts]
            h, w = img.shape[:2]
            det_img, enh = ue.enhance(img, mode)
            n_enh += bool(enh.get('applied'))
            dets = []
            for r in model(det_img, conf=args.conf, verbose=False):
                for b in r.boxes:
                    bx = [round(v, 1) for v in b.xyxy[0].tolist()]
                    c = int(b.cls[0])
                    dets.append({'bbox': bx, 'conf': round(b.conf[0].item(), 3), 'cls': c, 'name': r.names.get(c, str(c))})
            if not args.no_quality and gts and sum(1 for d in dets if d['conf'] >= 0.6
                                                   and max(_iou(d['bbox'], g) for g in gts) < 0.3) > 1:
                n_incomplete += 1
                continue
            cv2.imwrite(str(out_dir / fname), img, [cv2.IMWRITE_JPEG_QUALITY, 92])
        # 標註完整度：模型很有把握（conf ≥ 0.6）卻對不到任何標註框的魚 → 原資料集漏標
        #   漏標的圖會讓 Precision 被低估（真的魚被算成誤判），圖庫不收
        if not args.no_quality and gts:
            miss = sum(1 for d in dets if d['conf'] >= 0.6 and max(_iou(d['bbox'], g) for g in gts) < 0.3)
            if miss > max(1, 0.1 * len(gts)):
                n_incomplete += 1
                continue
        taken[major] += 1
        if not crop:
            shutil.copy(p, out_dir / fname)
        conn.execute("""INSERT INTO real_images (timestamp, file, img_w, img_h, origin, model, detections, ground_truth, src_w, source)
                        VALUES (?,?,?,?,?,?,?,?,?,?)""",
                     (datetime.now().timestamp(), f"roboflow/{fname}", w, h, 'roboflow_new', gal_model.name,
                      json.dumps(dets), json.dumps(gts), src_w, source))
        conn.commit()
        n_det += len(dets); n_gt += len(gts)
    # 全部完成 → 替換舊圖庫
    conn.execute("DELETE FROM real_images WHERE origin='roboflow'")
    conn.execute("UPDATE real_images SET origin='roboflow' WHERE origin='roboflow_new'")
    conn.commit()
    if not args.no_calib:
        auto_calibrate(conn)                          # 每個來源重新做族群參考校正
    conn.close()
    if final_dir.exists():
        shutil.rmtree(final_dir)
    out_dir.rename(final_dir)
    print(f"[圖庫] 原資料集漏標（模型有把握卻對不到標註）略過 {n_incomplete} 張；收 黑 {taken[0]}、紅 {taken[1]} 張")
    print(f"[OK] 圖庫 {sum(taken.values())} 張（{n_enh} 張有做水下增強）、偵測 {n_det} 框、標註 {n_gt} 框 → Dashboard「跨域對照」分頁")


if __name__ == "__main__":
    main()
