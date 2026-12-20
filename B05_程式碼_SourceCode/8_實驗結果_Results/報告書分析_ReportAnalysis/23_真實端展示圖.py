# ============================================================================
# 檔案 File：23_真實端展示圖.py
# 中文：產生報告書／簡報／海報用的「真實端偵測展示圖」（黑色吳郭魚＋紅色吳郭魚左右並排）
# English: Render the real-side detection figure (black + red tilapia side by side) for report/slides/poster
# 執行／位置 Usage：python 8_實驗結果_Results/報告書分析_ReportAnalysis/23_真實端展示圖.py
#                  python 23_真實端展示圖.py --try test/tesis__img_00269_jpg.jpg valid/redpond__543_jpg.jpg  （逐張預覽）
# ============================================================================
"""
與 Dashboard 真實端「上傳真魚照片」看到的畫面完全相同：
  偵測：真實端模型 best_real.pt，信心門檻 0.4，水下增強用後端設定（預設 auto）——與 /api/real-detect 相同
  校正：照片來源（檔名前綴 tesis / redpond / tank52 / ijui / tankclose）各自的相機校正（real_calib 資料表）
  畫法（1_儀表板_Dashboard/index.html 的 paintFrame）：
    列入量測（體長在魚種正常範圍內，且框沒有被影像邊緣切到）→ 彩色實線框＋白邊，標籤「Black_Tilapia L_25.3cm W_320g」
    不列入量測（體長超出範圍＝魚離鏡頭太近、被擋住或斜對鏡頭；或魚身被畫面邊緣切到）→ 灰色細框，不顯示公分公克
    魚多（> 5 隻）時，灰框不加標籤，避免蓋住畫面
輸出：本資料夾 真實端展示圖.jpg（3636×1800，左黑右紅，中間白色間隔）
照片取自 6_資料集_Datasets/真實端資料集_RealTilapia 的 test／valid（未參與訓練）
"""
import sys as _sys
try: _sys.stdout.reconfigure(encoding="utf-8")
except Exception: pass
import sqlite3
from pathlib import Path
import cv2
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
_sys.path.insert(0, str(ROOT / '2_後端_Backend'))
import size_estimator as se                                   # 體長體重公式與魚種正常範圍
import underwater_enhance as ue                               # 水下影像增強（與後端相同）

DB = ROOT / '7_執行資料_Runtime' / 'fish_ecosystem.db'
DATA = ROOT / '6_資料集_Datasets' / '真實端資料集_RealTilapia'
MODEL = ROOT / '5_模型權重_Models' / 'best_real.pt'
OUT = HERE / '真實端展示圖.jpg'
PANELS = ['test/tesis__img_00269_jpg.jpg',                     # 左：黑色吳郭魚（清水池，test）
          'valid/redpond__543_jpg.jpg']                       # 右：紅色吳郭魚（valid）
REAL_CONF = 0.4                                                # 與後端 REAL_CONF 相同
SIDE, GAP = 1800, 36                                           # 每格邊長、中間間隔（像素）
EDGE_MARGIN = 0.01                                             # 與後端相同：離邊緣 < 1% 視為被切到
FS = 40                                                        # 標籤字級
COL = {'black': (34, 38, 45), 'white': (255, 77, 109), 'default': (255, 176, 32)}
TAG = {'black': 'Black_Tilapia', 'white': 'Red_Tilapia', 'default': 'Tilapia'}
GRAY = (150, 162, 175)


def font():
    for p in ['C:/Windows/Fonts/timesbd.ttf', str(Path.home() / '.fonts/timesbd.ttf'),
              '/usr/share/fonts/truetype/msttcorefonts/Times_New_Roman_Bold.ttf']:
        if Path(p).exists():
            return ImageFont.truetype(p, FS)
    return ImageFont.load_default()


def settings(conn):
    """各來源的相機校正（與後端 get_calibs 相同）＋ 真實端水下增強模式"""
    s = dict(conn.execute("SELECT key, value FROM settings").fetchall())
    cal = {'_default': {'depth_m': float(s.get('real_depth_m', 0.6)), 'fov_h': float(s.get('real_fov_h', 60))}}
    for src, dep, fov in conn.execute("SELECT source, depth_m, fov_h FROM real_calib"):
        cal[src] = {'depth_m': dep, 'fov_h': fov}
    return cal, s.get('enhance_real', 'auto')


def detect(model, img, enh_mode):
    """與後端 run_real_yolo 相同：先水下增強，再用真實端模型偵測"""
    det_img, _ = ue.enhance(img, enh_mode)
    r = model(det_img, conf=REAL_CONF, verbose=False)[0]
    return [{'bbox': [round(v, 1) for v in b.xyxy[0].tolist()], 'conf': round(b.conf[0].item(), 3),
             'name': r.names.get(int(b.cls[0]), '')} for b in r.boxes]


def panel(model, cal, enh_mode, rel, ft):
    """畫一格：偵測 → 依來源校正算體長體重 → 灰框在下、彩色框在上 → 標籤避開重疊"""
    path = DATA / rel.split('/')[0] / 'images' / rel.split('/')[1]
    img = cv2.imread(str(path))
    h, w = img.shape[:2]
    src = path.name.split('__')[0]
    c = cal.get(src) or cal['_default']
    dets = detect(model, img, enh_mode)
    for d in dets:
        d['species'] = se.species_of(d.get('name'))
        x1, y1, x2, y2 = d['bbox']
        est = se.estimate(se.body_length_px(x2 - x1, y2 - y1), c['depth_m'], w, c['fov_h'], d['species'])
        d['L'], d['W'] = est['length_cm'], est['weight_g']
        m = EDGE_MARGIN * max(w, h)
        edge = x1 < m or y1 < m or x2 > w - m or y2 > h - m
        d['ok'] = se.range_flag(d['L'], d['species']) == 'ok' and not edge
    im = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB)).resize((SIDE, SIDE), Image.LANCZOS)
    k = SIDE / w
    g = ImageDraw.Draw(im)
    lw = round(3 * FS / 13)                                    # 線寬隨字級放大
    order = sorted(range(len(dets)), key=lambda i: dets[i]['ok'])
    for i in order:                                            # 第一輪：框
        d = dets[i]; x1, y1, x2, y2 = [v * k for v in d['bbox']]
        if d['ok']:
            g.rectangle([x1, y1, x2, y2], outline=(255, 255, 255), width=lw + 4)
            g.rectangle([x1, y1, x2, y2], outline=COL.get(d['species'], COL['default']), width=lw)
        else:
            g.rectangle([x1, y1, x2, y2], outline=GRAY, width=max(2, lw // 2))
    placed, crowd = [], len(dets) > 5
    hit = lambda a: any(a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3] for b in placed)
    for i in reversed(order):                                  # 第二輪：標籤（列入量測的先放）
        d = dets[i]; x1, y1, x2, y2 = [v * k for v in d['bbox']]
        if not d['ok'] and crowd:
            continue
        parts = [TAG.get(d['species'], 'Tilapia')]
        if d['ok']:
            parts += [f"L_{d['L']:.1f}cm", f"W_{round(d['W'])}g"]
        if not crowd or not d['ok']:
            parts.append(f"{d['conf']:.2f}")
        label = ' '.join(parts)
        tw, LH = g.textlength(label, font=ft) + 2 * FS // 3, FS + FS // 2
        tx = max(0, min(x1, SIDE - tw))
        cands = [y1 - LH - 2, y2 + 2] + [v for j in range(1, 9) for v in (y1 - LH - 2 - j * (LH + 2), y2 + 2 + j * (LH + 2))]
        ty = next((t for t in cands if 0 <= t and t + LH <= SIDE and not hit((tx, t, tw, LH))), None)
        if ty is None:
            ty = min(max(0, y1 - LH - 2), SIDE - LH)
        placed.append((tx, ty, tw, LH))
        col = COL.get(d['species'], COL['default']) if d['ok'] else (90, 100, 112)
        if ty > y2 or ty + LH < y1:                            # 標籤離框遠時畫引線
            lx = x1 + min(20, (x2 - x1) / 2)
            g.line([lx, ty + LH if ty < y1 else ty, lx, y1 if ty < y1 else y2], fill=col, width=3)
        g.rectangle([tx, ty, tx + tw, ty + LH], fill=col)
        g.text((tx + FS // 3, ty + FS // 4), label, font=ft, fill=(255, 255, 255))
    n_ok = sum(d['ok'] for d in dets)
    print(f"{rel}: 偵測 {len(dets)} 隻，列入量測 {n_ok} 隻，灰框 {len(dets) - n_ok} 隻")
    return im


def main():
    from ultralytics import YOLO
    model = YOLO(str(MODEL))
    conn = sqlite3.connect(DB)
    cal, enh_mode = settings(conn)
    conn.close()
    ft = font()
    if len(_sys.argv) > 2 and _sys.argv[1] == '--try':        # 逐張預覽，挑展示用照片
        for rel in _sys.argv[2:]:
            panel(model, cal, enh_mode, rel, ft).resize((900, 900)).save(HERE / f"_預覽_{Path(rel).stem}.jpg", quality=85)
        return
    out = Image.new('RGB', (SIDE * 2 + GAP, SIDE), (255, 255, 255))
    for j, rel in enumerate(PANELS):
        out.paste(panel(model, cal, enh_mode, rel, ft), (j * (SIDE + GAP), 0))
    out.save(OUT, quality=92)
    print('輸出', OUT)


if __name__ == '__main__':
    main()
