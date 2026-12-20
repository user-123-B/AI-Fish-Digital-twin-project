# ============================================================================
# 檔案 File：03_flask_backend.py
# 中文：後端主程式（Flask，port 5000）：接收 Unity 畫面做 YOLOv8 偵測、換算體長體重、記錄批次實驗樣本、真實端照片偵測，並提供儀表板網頁與現場監測站讀取的 API
# English: Main backend server (Flask, port 5000): YOLOv8 detection on Unity frames, length/weight estimation, batch-experiment sampling, real-photo detection, and the APIs used by the dashboard and the field station
# 執行／位置 Usage：python 2_後端_Backend/03_flask_backend.py（建議用 run_backend.bat，停掉會自動重啟）
# ============================================================================
"""
魚隻體型估測系統 - Flask 後端（跨域整合：虛擬端 + 真實端）

【主題：基於AI影像辨識之虛擬魚隻體型估測與智慧監測系統】
- YOLOv8 影像偵測 → 取得魚的 bounding box
- 針孔相機模型：bbox 寬(px) + 深度(m) + 相機 FOV → 體長(cm)
- 異速生長公式 W = a·L^b → 體重(g)
- 虛擬端：深度與真實體長由 Unity 引擎提供 → 可量化估測精度（MAE/MAPE）
- 真實端：Roboflow 真魚影像 → 同一套偵測/估測；有標註框 → 可量化偵測精度（P/R）
          公開資料集沒有拍攝距離 → 每個來源各自校正（族群參考校正，或用「一尾已知體長」反推）
          體長超出魚種正常範圍的框另外標示、不納入統計

API（虛擬端）：
  POST /api/yolo-detect     YOLOv8 偵測 Unity 畫面（帶 gt 引擎深度 → 體長體重，存成虛擬端畫面）
  POST /api/sim-frame       模擬餵送器的虛擬畫面
  GET  /api/sim-latest      最新虛擬端畫面 + 偵測框 + 體長體重
  POST /api/size-estimate   Unity 直接送框寬高+深度+真值，批次估體型
  GET  /api/size-stats      虛擬端體型統計（Dashboard 主資料來源）
  GET  /api/size-logs       虛擬端體型估測日誌
API（真實端 / 跨域）：
  POST /api/real-detect     上傳真魚照片 → 即時偵測 + 估測
  GET  /api/real-gallery    真實端影像清單（含偵測框、標註框、估測體長體重）
  GET  /api/real-stats      真實端統計（偵測 P/R、平均體長、分布）
  GET/POST /api/real-calib  真實端相機校正（族群參考自動校正 / 直接設深度 / 一尾已知體長反推）
  GET  /api/species         魚種學名、L-W 參數、正常範圍
  GET  /api/domain-gap      跨域評估 2×2（合成/真實訓練 × 合成/真實測試）
  GET  /real-img/<path>     真實端影像檔
  GET/POST /api/enhance     水下增強模式（虛擬端 / 真實端，off/auto/color/full）
  GET  /api/enhance-preview 增強後影像預覽
API（批次實驗，batch_experiment.py）：
  GET/POST /api/batch/command   Dashboard 下達開始 / 停止，Unity 輪詢取走
  POST /api/batch/start、/api/batch/end   Unity 回報每批開始 / 結束（含真值）
  POST /api/batch/calibrate     用校正組（第 1 輪）選信心度門檻、擬合姿態校正係數
  GET  /api/batch/results       每批真值 vs 估測（現場監測站也讀這支）
API（水質，water_quality.py）：
  POST /api/water           現場監測站每 10 秒送一筆水質（溶氧、pH、水溫、濁度、TDS）
  GET  /api/water           最新水質、判斷結果、最近 N 分鐘趨勢（儀表板）
  POST /api/water/scenario  監測站沒開時，切換後端模擬的展示情境
  GET  /health              健康檢查
"""

from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
import sqlite3
import logging
import math
import sys
import threading
import time
import uuid
from datetime import datetime
import json as _json
from pathlib import Path

import numpy as np
import cv2
from ultralytics import YOLO

import paths as P
from _01_database_setup import init_database
import size_estimator as se
import underwater_enhance as ue
import batch_experiment as bx          # 批次實驗：一整批魚的體型估測與驗證（本題核心）
import water_quality as wq             # 水質：現場監測站送來的溶氧、pH、水溫、濁度、TDS（監測站沒開時後端模擬）

app = Flask(__name__)
CORS(app)

# =====================================================
# 長時間展示的穩定性（展示當天連續跑數小時也不中斷）
# =====================================================
# 1) SQLite：Unity 每秒送畫面、儀表板每 2 秒讀統計，多執行緒同時寫入時等候最多 15 秒，不會丟出 database is locked
_sqlite_connect = sqlite3.connect
def _connect_with_timeout(*a, **k):
    k.setdefault('timeout', 15)
    return _sqlite_connect(*a, **k)
sqlite3.connect = _connect_with_timeout

# 2) 不印每一筆請求（Unity 每秒數筆，數小時後主控台輸出量很大，拖慢後端）
logging.getLogger('werkzeug').setLevel(logging.ERROR)


def disable_console_quickedit():
    """Windows 主控台的「快速編輯模式」：在黑色視窗裡點一下滑鼠就會進入選取狀態，
    程式一輸出文字就被暫停 → 後端看起來「突然停掉」、Unity 收不到結果。啟動時關掉這個模式。"""
    if not sys.platform.startswith('win'):
        return
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        h = k32.GetStdHandle(-10)                     # STD_INPUT_HANDLE
        mode = ctypes.c_uint32()
        if k32.GetConsoleMode(h, ctypes.byref(mode)):
            ENABLE_QUICK_EDIT, ENABLE_EXTENDED_FLAGS = 0x0040, 0x0080
            k32.SetConsoleMode(h, (mode.value & ~ENABLE_QUICK_EDIT) | ENABLE_EXTENDED_FLAGS)
            print("[穩定] 已關閉主控台快速編輯模式（點黑色視窗不會再暫停後端）")
    except Exception as e:
        print(f"[穩定] 無法關閉快速編輯模式：{e}")


# 3) YOLO 推論鎖：Unity 畫面、上傳真魚照片、預覽可能同時進來，同一個模型一次只跑一張，避免多執行緒同時推論出錯
_infer_lock = threading.Lock()
_init_lock = threading.Lock()

DB_PATH = P.DB_PATH
REAL_GALLERY = P.REAL_GALLERY          # 真實端影像存放處
MODELS_DIR = P.MODELS


def _pick(*cands):
    """依序挑第一個存在的權重檔"""
    for c in cands:
        if Path(c).exists():
            return str(c)
    return cands[-1]


# 虛擬端：優先用 Unity 合成資料微調的權重
YOLO_MODEL_PATH = _pick(MODELS_DIR / "best_sim.pt", P.BASE_WEIGHTS)
# 真實端：優先用 Roboflow 真魚微調的權重（沒有就退回合成權重，正好就是「跨域直接套用」）
REAL_MODEL_PATH = _pick(MODELS_DIR / "best_real.pt", MODELS_DIR / "best_sim.pt", P.BASE_WEIGHTS)

# ===== 相機參數（需與 Unity 擷取相機一致！）=====
# Unity Camera 的 Field of View 是「垂直」FOV，這裡用水平 FOV 換算體長。
# 水平 FOV = 2·atan( tan(垂直FOV/2) · 寬高比 )。預設值僅供啟動，實際以 Unity 送來的為準。
CAM_FOV_H_DEG = 60.0    # 相機水平視角（度）

yolo_model = None
real_model = None


def unify_yolo_names(model):
    """YOLO 類別名稱統一為 Black_Tilapia / Red_Tilapia（虛實兩端一致）。
    只改名稱對照、不動權重，偵測結果與原模型完全相同；舊權重的 black_tilapia、學名都會自動對應。"""
    try:
        net = model.model
        net.names = {int(k): SPECIES_TAG.get(species_of(v), v) for k, v in dict(net.names).items()}
    except Exception as e:
        print(f"[warn] 類別名稱統一失敗（不影響偵測）：{e}")


ENHANCE_MODES = ('off', 'auto', 'color', 'full')


def get_enhance(side):
    """水下增強模式：side='sim'（虛擬端，預設 off）或 'real'（真實端，預設 auto）
    ※ 虛擬端模型用原始 Unity 畫面訓練，偵測時一致才不會掉精度；要開請連訓練資料一起增強"""
    conn = sqlite3.connect(DB_PATH)
    row = conn.execute("SELECT value FROM settings WHERE key=?", (f'enhance_{side}',)).fetchone()
    conn.close()
    v = row[0] if row else ('off' if side == 'sim' else 'auto')
    return v if v in ENHANCE_MODES else 'off'


def species_of(name):
    """模型類別名稱 → 魚種鍵（black / white / default）。
    兩端類別統一為 Black_Tilapia / Red_Tilapia（載入時 unify_yolo_names 對應）；舊權重的 black_tilapia、學名亦相容"""
    return se.species_of(name)


def init_system():
    global yolo_model, real_model
    init_database()
    bx.init(DB_PATH)
    wq.init(DB_PATH)
    REAL_GALLERY.mkdir(exist_ok=True)
    SIM_DIR.mkdir(exist_ok=True)
    (REAL_GALLERY / "upload").mkdir(exist_ok=True)
    # YOLO 只用一半 CPU 核心，留效能給 Unity 與錄影軟體（避免錄影卡頓）
    try:
        import os, torch
        torch.set_num_threads(max(1, (os.cpu_count() or 2) // 2))
        print(f"[perf] YOLO 推論執行緒：{torch.get_num_threads()}")
    except Exception:
        pass
    print(f"Loading 虛擬端 YOLO: {YOLO_MODEL_PATH}")
    yolo_model = YOLO(YOLO_MODEL_PATH)
    if REAL_MODEL_PATH == YOLO_MODEL_PATH:
        real_model = yolo_model
    else:
        print(f"Loading 真實端 YOLO: {REAL_MODEL_PATH}")
        real_model = YOLO(REAL_MODEL_PATH)
    for m in {id(yolo_model): yolo_model, id(real_model): real_model}.values():
        unify_yolo_names(m)
    print(f"[OK] YOLOv8 models loaded  類別：{list(yolo_model.names.values())} / {list(real_model.names.values())}")


@app.before_request
def _ensure_init():
    if not getattr(app, 'initialized', False):
        with _init_lock:                      # 第一批請求同時進來時，只載入一次模型
            if not getattr(app, 'initialized', False):
                init_system()
                app.initialized = True


# =====================================================
# 虛擬端畫面：存最新幀 + 偵測框（Dashboard 虛擬端檢視器用）
# =====================================================
SIM_DIR = P.SIM_FRAMES
SIM_KEEP = 30                      # 只保留最近 30 幀（循環覆寫檔案）
SPECIES_NAME = {k: v['zh'] for k, v in se.SPECIES.items()}          # 黑色吳郭魚 / 紅色吳郭魚 / 吳郭魚
SPECIES_TAG = {'black': 'Black_Tilapia', 'white': 'Red_Tilapia', 'default': 'Tilapia'}   # 兩端統一的 YOLO 顯示標籤
SPECIES_SCI = {k: v['sci'] for k, v in se.SPECIES.items()}           # 學名


def _iou(a, b):
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def size_sim_detections(dets, gts, img_w, fov_h):
    """虛擬端：每個偵測框配對 Unity 引擎投影框（IoU 最大且 ≥0.3）→ 取引擎深度與真實體長，
    以框寬 + 深度 + 視角算體長、異速生長算體重。沒配到的框不估（避免亂算）。"""
    used = set()
    for d in sorted(dets, key=lambda x: -x['conf']):
        best, bj = 0.0, -1
        for j, g in enumerate(gts or []):
            if j in used:
                continue
            v = _iou(d['bbox'], g['bbox'])
            if v > best:
                best, bj = v, j
        if bj >= 0 and best >= 0.3:
            used.add(bj)
            g = gts[bj]
            d['depth_m'] = round(float(g.get('depth_m', 0)), 3)
            if g.get('length_true_cm') is not None:
                d['length_true_cm'] = round(float(g['length_true_cm']), 2)
            if d.get('species', 'default') == 'default' and g.get('species'):
                d['species'] = g['species']          # 模型沒分魚種時，用引擎的魚種
            d['iou'] = round(best, 3)
            if g.get('bg'):
                d['bg'] = True                     # 背景魚（批次實驗時留在畫面上的其他魚）：照常顯示，不列入這一批的統計
            if g.get('side') is not None:
                d['side'] = bool(g['side'])        # 引擎判定是否側面（只供分析姿態篩選的效果，估測不用）
        if d.get('depth_m'):
            x1, y1, x2, y2 = d['bbox']
            est = se.estimate(abs(x2 - x1), d['depth_m'], img_w, fov_h, d.get('species', 'default'))
            d['length_cm'], d['weight_g'] = est['length_cm'], est['weight_g']
        d['name'] = SPECIES_NAME.get(d.get('species', 'default'), '吳郭魚')
        d['tag'] = SPECIES_TAG.get(d.get('species', 'default'), 'Tilapia')
        d['sci'] = SPECIES_SCI.get(d.get('species', 'default'))
        if d.get('length_cm'):
            d['range'] = se.range_flag(d['length_cm'], d.get('species', 'default'))
        qualify_sim(d, display_corr())
    return dets


# 畫面上只標「列入量測」的魚：與本方法相同的三個條件（信心度、姿態、體長合理範圍），
# 體長用姿態校正後的值（單尾誤差約 10%，比原始框換算的約 16% 準）。
# 只影響畫面標籤；批次實驗的統計仍由 batch_experiment 以原始樣本計算，結果與報告一致。
DISPLAY_CORR_DEFAULT = {'conf_min': 0.7, 'c0': 0.3643, 'c1': 1.665, 'c2': -0.0327, 'amin': 0.36, 'amax': 0.80}
_corr_cache = {'t': 0.0, 'v': None}


def display_corr():
    """目前的信心度門檻與姿態校正係數（批次實驗校正後存在資料庫；沒有時用報告中的係數）。每 30 秒讀一次"""
    now = time.time()
    if _corr_cache['v'] is None or now - _corr_cache['t'] > 30:
        c = None
        try:
            conn = sqlite3.connect(DB_PATH)
            c = bx.get_corr(conn)
            conn.close()
        except Exception:
            pass
        v = dict(DISPLAY_CORR_DEFAULT)
        if c:
            v.update({k: c[k] for k in DISPLAY_CORR_DEFAULT if c.get(k) is not None})
        _corr_cache.update(t=now, v=v)
    return _corr_cache['v']


def qualify_sim(d, corr):
    """虛擬端：判斷這個框是否「列入量測」（ok），並算姿態校正後的體長 len_c、體重 wt_c（d['bbox'] 為偵測影像座標）"""
    x1, y1, x2, y2 = d['bbox']
    w, h = max(x2 - x1, 1e-6), max(y2 - y1, 0.0)
    asp = h / w
    d['aspect'] = round(asp, 3)
    d['ok'], d['why'] = False, 'nodepth'
    if not d.get('length_cm'):
        return d
    sp = d.get('species', 'default')
    k = corr['c0'] + corr['c1'] * asp + corr['c2'] * math.log(max(w, 1.0))
    L = d['length_cm'] * min(max(k, 0.5), 2.0)
    lo, hi = se.SPECIES.get(sp, se.SPECIES['default'])['L_range']
    d['len_c'] = round(L, 1)
    d['wt_c'] = round(se.estimate_weight_g(L, sp), 0)
    if d.get('conf', 0) < corr['conf_min']:
        d['why'] = 'conf'                       # 信心度不足（多半是重疊、半尾）
    elif not corr['amin'] <= asp <= corr['amax']:
        d['why'] = 'pose'                       # 幾乎正對／背對鏡頭
    elif not lo <= L <= hi:
        d['why'] = 'range'                      # 校正後仍超出魚種正常範圍
    else:
        d['ok'], d['why'] = True, ''
    return d


def _scale_boxes(items, sx, sy):
    """複製一份框清單，bbox 依比例放大（偵測影像座標 → 高畫質顯示畫面座標）"""
    out = []
    for it in items:
        it = dict(it)
        if isinstance(it.get('bbox'), (list, tuple)) and len(it['bbox']) == 4:
            x1, y1, x2, y2 = it['bbox']
            it['bbox'] = [round(x1 * sx, 1), round(y1 * sy, 1), round(x2 * sx, 1), round(y2 * sy, 1)]
        out.append(it)
    return out


def store_sim_frame(image, dets, gts, source):
    """存一幀到 sim_frames/（循環覆寫），寫入 sim_frames 表，只保留最近 SIM_KEEP 筆"""
    SIM_DIR.mkdir(exist_ok=True)
    h, w = image.shape[:2]
    conn = sqlite3.connect(DB_PATH)
    cur = conn.execute("""INSERT INTO sim_frames (timestamp, file, img_w, img_h, source, detections, ground_truth)
                          VALUES (?,?,?,?,?,?,?)""",
                       (datetime.now().timestamp(), '', w, h, source, _json.dumps(dets), _json.dumps(gts or [])))
    fid = cur.lastrowid
    rel = f"frame_{fid % SIM_KEEP:02d}.jpg"
    cv2.imwrite(str(SIM_DIR / rel), image, [cv2.IMWRITE_JPEG_QUALITY, 92])
    conn.execute("UPDATE sim_frames SET file=? WHERE id=?", (rel, fid))
    conn.execute("DELETE FROM sim_frames WHERE id <= ?", (fid - SIM_KEEP,))
    conn.commit(); conn.close()
    return fid


# =====================================================
# API: YOLOv8 偵測（Unity 07 即時送畫面）
# =====================================================
bx.register(app)          # /api/batch/command、/api/batch/start、/api/batch/end、/api/batch/results
wq.register(app)          # /api/water、/api/water/scenario


@app.route('/')
def dashboard_page():
    """瀏覽器開 http://localhost:5000 即可看儀表板（與直接開 html 檔相同）"""
    d = P.ROOT / '1_儀表板_Dashboard'
    name = 'index.html' if (d / 'index.html').exists() else '05_dashboard.html'
    return send_from_directory(str(d), name)


@app.route('/api/yolo-detect', methods=['POST'])
def yolo_detect():
    """YOLOv8 偵測虛擬端畫面。
    輸入（擇一）：{image_b64}（Unity 07 主用）、{image_path}（測試）、multipart file
    選填：
      gt     Unity 引擎投影框 [{species, bbox:[x1,y1,x2,y2], depth_m, length_true_cm}]（影像座標、左上原點）
             → 每個 YOLO 框配對引擎深度，算體長/體重，並存成 Dashboard 虛擬端畫面
      depths 舊版：依序對應每框深度（公尺）
      fov_h  相機水平視角（度）
    回傳 detections：bbox、confidence、species、name、length_cm、weight_g（Unity 疊層直接畫）"""
    import base64
    try:
        image, frame_id, conf_thr, display = None, 0, 0.25, None
        depths, gts, fov_h = None, None, CAM_FOV_H_DEG
        if request.content_type and 'multipart/form-data' in request.content_type:
            frame_id = int(request.form.get('frame_id', 0))
            conf_thr = float(request.form.get('conf', conf_thr))
            file = request.files.get('image')
            if file is None:
                return jsonify({'error': 'no image file'}), 400
            image = cv2.imdecode(np.frombuffer(file.read(), np.uint8), cv2.IMREAD_COLOR)
        else:
            data = request.get_json(silent=True) or {}
            frame_id = data.get('frame_id', 0)
            conf_thr = float(data.get('conf', conf_thr))
            depths = data.get('depths')
            gts = data.get('gt')
            fov_h = float(data.get('fov_h', CAM_FOV_H_DEG))
            if data.get('image_b64'):
                image = cv2.imdecode(np.frombuffer(base64.b64decode(data['image_b64']), np.uint8), cv2.IMREAD_COLOR)
            if data.get('display_b64'):        # Unity 另附的高畫質顯示畫面（只給儀表板／監測站看，不進偵測）
                display = cv2.imdecode(np.frombuffer(base64.b64decode(data['display_b64']), np.uint8), cv2.IMREAD_COLOR)
            elif data.get('image_path'):
                image = cv2.imread(data['image_path'])
        if image is None:
            return jsonify({'error': 'no valid image (image_b64 / image_path / file)'}), 400

        img_h, img_w = image.shape[:2]
        det_img, enh = ue.enhance(image, get_enhance('sim'))   # 水下增強只給 YOLO 看，框畫回原圖
        dets = []
        with _infer_lock:
            results = list(yolo_model(det_img, conf=conf_thr, verbose=False))
        for result in results:
            for box in result.boxes:
                x1, y1, x2, y2 = [round(v, 1) for v in box.xyxy[0].tolist()]
                cid = int(box.cls[0])
                dets.append({'bbox': [x1, y1, x2, y2], 'conf': round(box.conf[0].item(), 3),
                             'class_id': cid, 'species': species_of(result.names.get(cid, ''))})

        if depths and not gts:          # 舊版：依序給深度 → 轉成 gt 格式沿用同一套配對
            gts = [{'bbox': d['bbox'], 'depth_m': depths[i]} for i, d in enumerate(dets) if i < len(depths)]
        dets = size_sim_detections(dets, gts, img_w, fov_h)

        conn = sqlite3.connect(DB_PATH)
        conn.execute("""INSERT INTO yolo_detections (frame_id, timestamp, detected_count, confidence_scores,
                        bounding_boxes, species_predictions) VALUES (?,?,?,?,?,?)""",
                     (frame_id, datetime.now().timestamp(), len(dets), _json.dumps([d['conf'] for d in dets]),
                      _json.dumps([d['bbox'] for d in dets]), _json.dumps([d['species'] for d in dets])))
        conn.commit(); conn.close()
        if display is not None:              # 存高畫質畫面，框座標等比放大（偵測與估測仍以偵測影像計算）
            dh, dw = display.shape[:2]
            store_sim_frame(display, _scale_boxes(dets, dw / img_w, dh / img_h),
                            _scale_boxes(gts or [], dw / img_w, dh / img_h), 'unity')
        else:
            store_sim_frame(image, dets, gts, 'unity')
        # 批次實驗進行中：記錄這一幀的偵測率，以及 YOLOv8 框估出的體長體重
        if gts:                                # 偵測率只算這一批的魚（背景魚不計）
            bg_n = sum(1 for g in gts if g.get('bg'))
            bx.record_frame(len(gts) - bg_n, len(dets) - sum(1 for d in dets if d.get('bg')),
                            sum(1 for d in dets if 'iou' in d and not d.get('bg')),
                            sum(1 for g in gts if g.get('side') and not g.get('bg')),
                            sum(1 for d in dets if d.get('side') and not d.get('bg')))
        _prune_detection_log()
        bx.record([{'species': d.get('species'), 'bbox_w': d['bbox'][2] - d['bbox'][0],
                    'bbox_h': d['bbox'][3] - d['bbox'][1], 'depth_m': d.get('depth_m'),
                    'length_cm': d.get('length_cm'), 'weight_g': d.get('weight_g'),
                    'true_cm': d.get('length_true_cm'), 'conf': d.get('conf'), 'side': d.get('side')}
                   for d in dets if d.get('length_cm') and d.get('length_true_cm') is not None and not d.get('bg')], 'yolo')

        # Unity 疊層相容欄位
        out = [{**d, 'confidence': d['conf']} for d in dets]
        return jsonify({'frame_id': frame_id, 'image_w': img_w, 'image_h': img_h,
                        'detection_count': len(out), 'detections': out, 'enhance': enh}), 200
    except Exception as e:
        print(f"YOLO detection error: {e}")
        return jsonify({'error': str(e)}), 400


_det_log_n = [0]


def _prune_detection_log():
    """yolo_detections 只是原始紀錄，每 600 幀清一次，只留最近 3,000 筆（長時間展示資料庫不會一直變大）"""
    _det_log_n[0] += 1
    if _det_log_n[0] % 600:
        return
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.execute("DELETE FROM yolo_detections WHERE id < (SELECT MAX(id) FROM yolo_detections) - 3000")
        conn.commit(); conn.close()
    except Exception as e:
        print(f"[穩定] 清理偵測紀錄失敗（不影響運作）：{e}")


@app.route('/api/sim-frame', methods=['POST'])
def sim_frame():
    """模擬餵送器（12）送的虛擬畫面：{image_b64, fov_h, detections:[{bbox, conf, species, depth_m, length_true_cm}]}
    不跑 YOLO（畫面是程式畫的），直接用給定框與深度算體長體重，存成虛擬端畫面。"""
    import base64
    try:
        d = request.get_json() or {}
        image = cv2.imdecode(np.frombuffer(base64.b64decode(d['image_b64']), np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            return jsonify({'error': '無法解碼影像'}), 400
        fov_h = float(d.get('fov_h', CAM_FOV_H_DEG))
        dets = [{'bbox': x['bbox'], 'conf': round(float(x.get('conf', 0.9)), 3),
                 'species': x.get('species', 'default')} for x in d.get('detections', [])]
        gts = [{'bbox': x['bbox'], 'species': x.get('species'), 'depth_m': x['depth_m'],
                'length_true_cm': x.get('length_true_cm')} for x in d.get('detections', [])]
        dets = size_sim_detections(dets, gts, image.shape[1], fov_h)
        fid = store_sim_frame(image, dets, gts, 'mock')
        return jsonify({'status': 'ok', 'id': fid, 'n': len(dets)}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 400


@app.route('/api/sim-latest', methods=['GET'])
def sim_latest():
    """最新一幀虛擬端畫面（Dashboard 虛擬端檢視器）"""
    conn = sqlite3.connect(DB_PATH)
    row = conn.execute("""SELECT id, timestamp, file, img_w, img_h, source, detections, ground_truth
                          FROM sim_frames WHERE file != '' ORDER BY id DESC LIMIT 1""").fetchone()
    conn.close()
    if not row or not (SIM_DIR / row[2]).exists():      # 沒資料或影像檔已不在（例如搬移資料夾後）
        return jsonify({'status': 'no_data'}), 200
    fid, ts, f, w, h, src, dj, gj = row
    dets = _json.loads(dj or '[]')
    # 本幀誤差只算「列入量測」的框（姿態校正後體長），與畫面上顯示的數字一致；舊資料沒有 ok 欄位時沿用原始體長
    has_ok = any('ok' in x for x in dets)
    sized = [x for x in dets if (x.get('ok') if has_ok else x.get('length_cm'))]
    err = [abs((x.get('len_c') or x['length_cm']) - x['length_true_cm']) for x in sized if x.get('length_true_cm')]
    return jsonify({'id': fid, 'timestamp': ts, 'url': f"/sim-img/{f}?v={fid}", 'img_w': w, 'img_h': h,
                    'source': src, 'detections': dets, 'ground_truth': _json.loads(gj or '[]'),
                    'n_ok': sum(1 for x in dets if x.get('ok')) if has_ok else None,
                    'frame_mae_cm': round(sum(err) / len(err), 2) if err else None}), 200


@app.route('/sim-img/<path:fname>')
def sim_img(fname):
    return send_from_directory(SIM_DIR.resolve(), fname)


# =====================================================
# API: 體型估測（Unity 批次送框寬高+深度+真值）
# =====================================================
@app.route('/api/size-estimate', methods=['POST'])
def size_estimate():
    """收 Unity 送來的整批魚（框寬高px + 深度 + 真值），算體長/體重存庫。
    body: {frame_id, image_w, fov_h, source?, samples:[{species,bbox_w_px,bbox_h_px,depth_m,length_true_cm}]}
    source：'unity'（Unity SizeEstimator，預設）或 'mock'（12_mock_feeder 模擬資料）→ Dashboard 標示虛擬端資料來源"""
    try:
        d = request.get_json()
        frame_id = d.get('frame_id', 0)
        img_w = float(d.get('image_w', 640))
        fov_h = float(d.get('fov_h', CAM_FOV_H_DEG))
        samples = d.get('samples', [])
        feed = d.get('source') if d.get('source') in ('unity', 'mock') else 'unity'

        ts = datetime.now().timestamp()
        conn = sqlite3.connect(DB_PATH)
        saved = 0
        bsamp = []
        for s in samples:
            if s.get('bg'):
                continue                              # 背景魚不列入
            bbox_w = float(s['bbox_w_px'])
            depth = float(s['depth_m'])
            if bbox_w <= 0 or depth <= 0:
                continue
            species = s.get('species', 'default')
            if species not in se.SPECIES:              # 相容 black_tilapia / red_tilapia / 學名
                species = se.species_of(species)
            est = se.estimate(bbox_w, depth, img_w, fov_h, species)
            true_cm = s.get('length_true_cm')
            conn.execute("""
                INSERT INTO fish_size
                (timestamp, frame_id, species, bbox_w_px, bbox_h_px, depth_m,
                 length_cm, weight_g, confidence, length_true_cm, source)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)
            """, (ts, frame_id, species, bbox_w, float(s.get('bbox_h_px', 0)),
                  depth, est['length_cm'], est['weight_g'], 1.0,
                  true_cm, feed))
            saved += 1
            bsamp.append({'species': species, 'bbox_w': bbox_w, 'bbox_h': float(s.get('bbox_h_px', 0)),
                          'depth_m': depth, 'length_cm': est['length_cm'], 'weight_g': est['weight_g'],
                          'true_cm': true_cm, 'conf': 1.0, 'side': True})
        conn.commit(); conn.close()
        if feed == 'unity':
            bx.record(bsamp, 'engine')            # 引擎投影框（理想框）對照組
        return jsonify({'status': 'ok', 'saved': saved}), 200
    except Exception as e:
        print(f"Size estimate error: {e}")
        return jsonify({'error': str(e)}), 400


# =====================================================
# 養殖建議：把估出來的體型翻成人話的養殖決策建議
# 門檻為吳郭魚/台灣鯛常見養殖實務參考值（非嚴格標準，供展示）
#   上市規格約 500–800g（體長約 25–30cm）；幼魚 <15cm；成長期 15–25cm
# =====================================================
def build_advice(overall, black, white):
    """養殖建議（正向/中性）：給儀表板「總覽」的養殖建議面板與右下角藍魚顧問用。level: good/info"""
    advice = []
    if not overall:
        return [{'level': 'info', 'title': '尚無資料',
                 'detail': '等待 Unity 送入體型估測資料。'}]

    avg_len = overall['avg_length_cm']
    avg_wt = overall['avg_weight_g']
    total_kg = overall['total_weight_kg']

    # 1. 成長階段（正向描述；異常的部分由 build_alerts 處理）
    if avg_len >= 25:
        advice.append({'level': 'good', 'title': '已達上市規格',
            'detail': f'平均體長 {avg_len}cm（約 {avg_wt}g），已達可上市規格，可規劃分批出貨。'})
    elif avg_len >= 15:
        advice.append({'level': 'info', 'title': '育成期',
            'detail': f'平均體長 {avg_len}cm（約 {avg_wt}g），成長中。維持穩定投餵，定期監測體型變化。'})
    else:
        advice.append({'level': 'info', 'title': '幼魚培育',
            'detail': f'平均體長 {avg_len}cm，處於幼魚階段。維持高頻投餵與適溫，觀察成長。'})

    # 2. 生物量（總重）供投餵/載重規劃
    advice.append({'level': 'info', 'title': '目前生物量',
        'detail': f'池內估計總重約 {total_kg} kg（樣本 {overall["count"]} 尾）。可依此推估投餵量與出貨載重。'})

    # 3. 黑紅魚種比較（若兩種都有）
    if black and white:
        diff = round(abs(black['avg_length_cm'] - white['avg_length_cm']), 1)
        if diff > 3:
            faster = ('黑色吳郭魚 (O. niloticus)' if black['avg_length_cm'] > white['avg_length_cm']
                      else '紅色吳郭魚 (O. mossambicus × O. niloticus)')
            advice.append({'level': 'info', 'title': '魚種成長差異',
                'detail': f'{faster} 平均體長領先約 {diff}cm，可分別規劃投餵與出貨時程。'})

    return advice


def build_alerts(overall, err):
    """警告/異常提醒：給儀表板「總覽」的異常警示面板與左下角紅魚警官用。level: warn。無異常時回一則 good 安心訊息。"""
    alerts = []
    if not overall:
        return [{'level': 'good', 'title': '待命中',
                 'detail': '尚無資料，系統待命；有資料後將自動巡檢異常。'}]

    avg_len = overall['avg_length_cm']
    span = overall['max_length_cm'] - overall['min_length_cm']
    count = overall.get('count', 0)

    # 1. 體型差異過大 → 搶食、落後個體風險
    #    用變異係數 CV（標準差 / 平均）判斷；跨距 max−min 會隨樣本數變大，不適合當門檻
    #    養殖同批魚體長 CV 約 10% 內屬均勻，> 15% 建議分級
    cv = overall.get('cv_pct') or 0
    if cv > 15:
        alerts.append({'level': 'warn', 'title': '體型差異偏大',
            'detail': f'體長變異係數 {cv}%（跨距 {round(span,1)}cm），大小不均。建議分級分池，避免大魚搶食、落後個體受損。'})

    # 2. 成長遲緩：平均體長過小
    if avg_len < 15:
        alerts.append({'level': 'warn', 'title': '成長偏慢',
            'detail': f'平均體長僅 {avg_len}cm。請檢查投餵量、水溫（宜 26–30°C）與溶氧是否充足。'})

    # 3. 量測誤差偏高 → 相機校正
    if err and err.get('mape_pct') is not None and err['mape_pct'] > 12:
        alerts.append({'level': 'warn', 'title': '量測誤差偏高',
            'detail': f"估測 MAPE 達 {err['mape_pct']}%，超出建議範圍。請校正相機 FOV / 深度基準或提升影像品質。"})

    # 4. 偵測樣本過少 → YOLO / 光照
    if count < 5:
        alerts.append({'level': 'warn', 'title': '偵測數量偏低',
            'detail': f'目前僅偵測到 {count} 尾。請檢查 YOLO 模型、相機視角或池內光照是否足夠。'})

    if not alerts:
        alerts.append({'level': 'good', 'title': '無異常',
            'detail': '各項指標正常，體型均勻、量測穩定，未偵測到異常狀況。'})
    return alerts


# =====================================================
# API: 體型統計（Dashboard 主資料來源）
# =====================================================
@app.route('/api/size-stats', methods=['GET'])
def size_stats():
    """體型估測統計：給 Dashboard 的主要資料來源（取最近 N 筆）。"""
    try:
        limit = int(request.args.get('limit', 200))
        conn = sqlite3.connect(DB_PATH)
        cur = conn.cursor()
        cur.execute("""
            SELECT species, length_cm, weight_g, length_true_cm, source
            FROM fish_size ORDER BY id DESC LIMIT ?
        """, (limit,))
        rows = cur.fetchall()
        conn.close()

        if not rows:
            return jsonify({'status': 'no_data'}), 200

        def summarize(subset):
            if not subset:
                return None
            lens = [r[1] for r in subset if r[1]]
            wts = [r[2] for r in subset if r[2]]
            if not lens:
                return None
            sp = subset[0][0] if len({r[0] for r in subset}) == 1 else 'default'
            out_rng = sum(1 for r in subset if r[1] and se.range_flag(r[1], r[0]) != 'ok')
            return {
                'count': len(subset),
                'species': sp, 'zh': SPECIES_NAME.get(sp), 'sci': SPECIES_SCI.get(sp) if sp != 'default' else None,
                'out_of_range': out_rng,
                'avg_length_cm': round(sum(lens) / len(lens), 2),
                'cv_pct': round((sum((x - sum(lens) / len(lens)) ** 2 for x in lens) / len(lens)) ** 0.5
                                / (sum(lens) / len(lens)) * 100, 1),
                'min_length_cm': round(min(lens), 2),
                'max_length_cm': round(max(lens), 2),
                'avg_weight_g': round(sum(wts) / len(wts), 1) if wts else 0,
                'total_weight_kg': round(sum(wts) / 1000.0, 2) if wts else 0,
            }

        black = summarize([r for r in rows if r[0] == 'black'])
        white = summarize([r for r in rows if r[0] == 'white'])
        overall = summarize(rows)

        # 體長分布直方圖（給 Dashboard 畫圖，10 個 bin）
        all_lens = [r[1] for r in rows if r[1]]
        histogram = None
        if all_lens:
            lo, hi = min(all_lens), max(all_lens)
            span = max(hi - lo, 0.01)
            bins = [0] * 10
            for L in all_lens:
                idx = min(9, int((L - lo) / span * 10))
                bins[idx] += 1
            labels = [f"{lo + span*i/10:.1f}" for i in range(10)]
            histogram = {'labels': labels, 'counts': bins}

        # 誤差（若有真值）
        err = None
        pairs = [(r[1], r[3]) for r in rows if r[1] and r[3]]
        if pairs:
            aes = [abs(est - tru) for est, tru in pairs]
            apes = [abs(est - tru) / tru * 100 for est, tru in pairs if tru > 0]
            err = {
                'mae_cm': round(sum(aes) / len(aes), 2),
                'mape_pct': round(sum(apes) / len(apes), 2) if apes else None,
                'n': len(pairs),
            }

        return jsonify({
            'timestamp': datetime.now().isoformat(),
            'black': black, 'white': white, 'overall': overall,
            'histogram': histogram, 'error': err,
            'species_info': {k: se.species_info(k) for k in ('black', 'white')},
            # 虛擬端資料來源：unity = Unity 引擎、mock = 模擬餵送器（Dashboard 標示用）
            'feed': {'unity': sum(1 for r in rows if r[4] not in ('mock',)), 'mock': sum(1 for r in rows if r[4] == 'mock')},
            'advice': build_advice(overall, black, white),
            'alerts': build_alerts(overall, err),
        }), 200
    except Exception as e:
        print(f"Size stats error: {e}")
        return jsonify({'error': str(e)}), 400


# =====================================================
# API: 最近體型估測日誌（給 Dashboard 表格）
# =====================================================
@app.route('/api/size-logs', methods=['GET'])
def size_logs():
    """最近體型估測日誌（給 Dashboard 表格）。"""
    try:
        limit = int(request.args.get('limit', 60))
        conn = sqlite3.connect(DB_PATH)
        cur = conn.cursor()
        cur.execute("""
            SELECT species, bbox_w_px, depth_m, length_cm, weight_g, length_true_cm, source
            FROM fish_size ORDER BY id DESC LIMIT ?
        """, (limit,))
        rows = cur.fetchall()
        conn.close()
        logs = [{'species': r[0], 'name': SPECIES_NAME.get(r[0]), 'sci': SPECIES_SCI.get(r[0]),
                 'bbox_w': r[1], 'depth': r[2], 'length_cm': r[3], 'weight_g': r[4], 'true_cm': r[5],
                 'range': se.range_flag(r[3], r[0]) if r[3] else None,
                 'feed': 'mock' if r[6] == 'mock' else 'unity'} for r in rows]
        return jsonify({'logs': logs}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 400


# =====================================================
# 真實端（Roboflow 真魚影像）＋ 跨域評估
# =====================================================
IOU_THR = 0.5   # 偵測框與標註框 IoU ≥ 0.5 視為偵測正確（與 mAP@0.5 一致）
REAL_CONF = 0.4 # 真實端偵測信心門檻（測試集 P=0.84、R=0.80，見報告 5.5 節；13_real_fish_eval.py 圖庫同值）


EDGE_MARGIN = 0.01   # 框離影像邊緣小於影像邊長 1% 視為「被切到」（真實端畫面不標體長）

REAL_COLS = ("SELECT id, timestamp, file, img_w, img_h, origin, model, detections, ground_truth, "
             "COALESCE(src_w, img_w), COALESCE(source, origin) FROM real_images")


def get_calib(conn):
    """預設相機校正（沒有個別校正的來源用這組，例如 Dashboard 上傳的照片）"""
    rows = dict(conn.execute("SELECT key, value FROM settings").fetchall())
    return {'source': '_default', 'depth_m': float(rows.get('real_depth_m', 0.6)),
            'fov_h': float(rows.get('real_fov_h', 60)), 'method': 'manual', 'note': '預設機位'}


def get_calibs(conn):
    """每個資料來源的校正 {source: {depth_m, fov_h, method, note}}；'_default' 為預設"""
    out = {'_default': get_calib(conn)}
    for src, dep, fov, method, note in conn.execute(
            "SELECT source, depth_m, fov_h, method, note FROM real_calib"):
        out[src] = {'source': src, 'depth_m': dep, 'fov_h': fov, 'method': method, 'note': note}
    return out


def det_length_px(d):
    """偵測框 → 魚身長度（像素）。魚可能斜放 → 用寬高一起反推（見 size_estimator.body_length_px）"""
    x1, y1, x2, y2 = d['bbox']
    return se.body_length_px(x2 - x1, y2 - y1)


def auto_calibrate(conn, target_cm=se.REF_MEDIAN_CM):
    """族群參考校正：公開資料集沒有拍攝距離 → 每個來源各自把「偵測到的魚身長中位數」
    對齊養殖吳郭魚參考體長（REF_MEDIAN_CM），反推等效機位深度。
    等同「以已知體長的參考魚校正」，只是參考值換成族群中位數；有實測體長時請改用單尾校正。"""
    import statistics
    calibs = get_calibs(conn)
    by_src = {}
    for r in conn.execute(REAL_COLS + " WHERE origin='roboflow'"):
        src, src_w = r[10], r[9]
        fov = calibs.get(src, calibs['_default'])['fov_h']
        f_px = se.focal_length_px(src_w, fov)
        for d in _json.loads(r[7] or '[]'):
            by_src.setdefault(src, []).append(det_length_px(d) / f_px)
    done = {}
    for src, ratios in by_src.items():
        if len(ratios) < 3:
            continue
        fov = calibs.get(src, calibs['_default'])['fov_h']
        depth = round(target_cm / 100.0 / statistics.median(ratios), 4)
        conn.execute("""INSERT OR REPLACE INTO real_calib (source, depth_m, fov_h, method, note, updated)
                        VALUES (?,?,?,?,?,?)""",
                     (src, depth, fov, 'auto_ref', f'族群參考校正：中位體長對齊 {target_cm} cm（n={len(ratios)}）',
                      datetime.now().timestamp()))
        done[src] = depth
    conn.commit()
    return done


def iou(a, b):
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def match_boxes(dets, gts):
    """貪婪比對（信心度高的先配），回傳 (tp, fp, fn, 每個偵測配到的 IoU 或 None)"""
    order = sorted(range(len(dets)), key=lambda i: -dets[i]['conf'])
    used, ious = set(), [None] * len(dets)
    tp = 0
    for i in order:
        best, bj = 0.0, -1
        for j, g in enumerate(gts):
            if j in used:
                continue
            v = iou(dets[i]['bbox'], g)
            if v > best:
                best, bj = v, j
        if bj >= 0 and best >= IOU_THR:
            used.add(bj); tp += 1; ious[i] = round(best, 3)
    return tp, len(dets) - tp, len(gts) - tp, ious


def run_real_yolo(image, conf_thr=REAL_CONF, enhance_mode=None):
    """用真實端模型偵測（先做水下增強），回傳 ([{bbox, conf, cls, name}], 增強資訊)"""
    det_img, enh = ue.enhance(image, enhance_mode or get_enhance('real'))
    out = []
    with _infer_lock:
        results = list(real_model(det_img, conf=conf_thr, verbose=False))
    for r in results:
        for box in r.boxes:
            x1, y1, x2, y2 = [round(v, 1) for v in box.xyxy[0].tolist()]
            c = int(box.cls[0])
            out.append({'bbox': [x1, y1, x2, y2], 'conf': round(box.conf[0].item(), 3),
                        'cls': c, 'name': r.names.get(c, str(c))})
    return out, enh


def enrich_record(row, calibs):
    """real_images 一列 → 前端用的物件（依該來源的校正參數即時算體長體重、比對標註框）"""
    rid, ts, f, w, h, origin, model, det_json, gt_json, src_w, source = row
    # src_w：原始相機影像寬（裁切展示時，焦距像素仍以原圖為準；裁切等於數位變焦，不改變每像素對應角度）
    calib = calibs.get(source) or calibs['_default']
    dets = _json.loads(det_json or '[]')
    gts = _json.loads(gt_json or '[]')
    for d in dets:
        d['species'] = species_of(d.get('name'))
        d['label'] = SPECIES_NAME.get(d['species'], '吳郭魚')     # 顯示名稱：黑色吳郭魚 / 紅色吳郭魚
        d['tag'] = SPECIES_TAG.get(d['species'], 'Tilapia')         # 顯示標籤：Black_Tilapia / Red_Tilapia（與虛擬端一致）
        d['sci'] = SPECIES_SCI.get(d['species'])
        est = se.estimate(det_length_px(d), calib['depth_m'], src_w, calib['fov_h'], d['species'])
        d['length_cm'], d['weight_g'] = est['length_cm'], est['weight_g']
        d['range'] = se.range_flag(d['length_cm'], d['species'])   # ok / small / large
        # 列入量測（畫面只標這些框的 L_、W_）：體長在魚種正常範圍內，且框沒有被影像邊緣切到
        # （貼邊的框代表魚身只拍到一部分，框長偏短、算出的體長不可靠；只影響畫面標籤，統計仍以 range 計算）
        x1, y1, x2, y2 = d['bbox']
        m = EDGE_MARGIN * max(w or 1, h or 1)
        edge = x1 < m or y1 < m or x2 > (w or 0) - m or y2 > (h or 0) - m
        d['ok'] = d['range'] == 'ok' and not edge
        d['why'] = '' if d['ok'] else ('range' if d['range'] != 'ok' else 'edge')
        d['len_c'], d['wt_c'] = d['length_cm'], d['weight_g']
    rec = {'id': rid, 'timestamp': ts, 'url': f"/real-img/{f}", 'img_w': w, 'img_h': h,
           'origin': origin, 'source': source, 'model': model, 'detections': dets, 'ground_truth': gts,
           'calib': calib}
    if gts:
        tp, fp, fn, ious = match_boxes(dets, gts)
        for d, v in zip(dets, ious):
            d['iou'] = v
        rec.update({'tp': tp, 'fp': fp, 'fn': fn})
    return rec


def upload_source(fname, conn):
    """上傳照片用哪一組相機校正：檔名含資料來源代號（例如 tesis__img_01693.jpg、黑_ijui__xxx.jpg）
    就用該來源的校正（不同來源的拍攝距離差很多，用錯校正體長會差好幾倍而被判成範圍外）；
    沒有代號（自己拍的照片）→ 'upload'，用預設機位。展示用照片的檔名都保留了來源代號。"""
    n = (fname or '').lower()
    for (s,) in conn.execute("SELECT source FROM real_calib"):
        if s and f"{s.lower()}__" in n:
            return s
    return 'upload'


@app.route('/api/real-detect', methods=['POST'])
def real_detect():
    """Dashboard 上傳一張真魚照片 → 真實端 YOLO 偵測 → 存檔入庫 → 回傳偵測+估測結果"""
    try:
        file = request.files.get('image')
        if file is None:
            return jsonify({'error': 'no image file'}), 400
        raw = file.read()
        image = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            return jsonify({'error': '無法解碼影像'}), 400
        conf_thr = float(request.form.get('conf', REAL_CONF))
        h, w = image.shape[:2]
        dets, enh = run_real_yolo(image, conf_thr)

        rel = f"upload/{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}.jpg"
        cv2.imwrite(str(REAL_GALLERY / rel), image)
        conn = sqlite3.connect(DB_PATH)
        src = upload_source(file.filename, conn)     # 檔名含來源代號 → 用該來源的相機校正
        cur = conn.execute("""
            INSERT INTO real_images (timestamp, file, img_w, img_h, origin, model, detections, ground_truth, src_w, source)
            VALUES (?,?,?,?,?,?,?,?,?,?)
        """, (datetime.now().timestamp(), rel, w, h, 'upload', Path(REAL_MODEL_PATH).name,
              _json.dumps(dets), '[]', w, src))
        rid = cur.lastrowid
        conn.commit()
        row = conn.execute(REAL_COLS + " WHERE id=?", (rid,)).fetchone()
        rec = enrich_record(row, get_calibs(conn))
        conn.close()
        rec['enhance'] = enh
        return jsonify(rec), 200
    except Exception as e:
        print(f"Real detect error: {e}")
        return jsonify({'error': str(e)}), 400


@app.route('/api/real-gallery', methods=['GET'])
def real_gallery():
    """真實端影像清單（最新在前）。?origin=roboflow|upload 可篩選"""
    try:
        limit = int(request.args.get('limit', 40))
        origin = request.args.get('origin')
        conn = sqlite3.connect(DB_PATH)
        q = REAL_COLS
        args = []
        if origin:
            q += " WHERE origin=?"; args.append(origin)
        q += " ORDER BY id DESC LIMIT ?"; args.append(limit)
        rows = conn.execute(q, args).fetchall()
        calibs = get_calibs(conn)
        conn.close()
        return jsonify({'calib': calibs['_default'], 'items': [enrich_record(r, calibs) for r in rows]}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 400


def _hist(vals, nb=10):
    if not vals:
        return None
    lo, hi = min(vals), max(vals)
    span = max(hi - lo, 0.01)
    bins = [0] * nb
    for v in vals:
        bins[min(nb - 1, int((v - lo) / span * nb))] += 1
    return {'labels': [f"{lo + span*i/nb:.1f}" for i in range(nb)], 'counts': bins}


@app.route('/api/real-stats', methods=['GET'])
def real_stats():
    """真實端統計：偵測 Precision/Recall（對標註框）、黑/紅吳郭魚各自的估計體長體重、體長分布
    體長超出該魚種正常範圍（size_estimator.SPECIES L_range）的框不納入體長體重統計，另計 out_of_range"""
    try:
        conn = sqlite3.connect(DB_PATH)
        rows = conn.execute(REAL_COLS + " ORDER BY id DESC LIMIT 500").fetchall()
        calibs = get_calibs(conn)
        conn.close()
        species_info = {k: se.species_info(k) for k in ('black', 'white')}
        if not rows:
            return jsonify({'status': 'no_data', 'calib': calibs['_default'], 'calibs': list(calibs.values()),
                            'model': Path(REAL_MODEL_PATH).name, 'species_info': species_info}), 200

        recs = [enrich_record(r, calibs) for r in rows]
        dets = [d for r in recs for d in r['detections']]
        ok = [d for d in dets if d.get('range') == 'ok']
        confs = [d['conf'] for d in dets]
        labeled = [r for r in recs if r['ground_truth']]
        tp = sum(r['tp'] for r in labeled); fp = sum(r['fp'] for r in labeled); fn = sum(r['fn'] for r in labeled)
        matched_ious = [d['iou'] for r in labeled for d in r['detections'] if d.get('iou')]

        def summ(sub, key=None):
            if not sub:
                return None
            L = [d['length_cm'] for d in sub]; W = [d['weight_g'] for d in sub]
            out = {'count': len(sub), 'avg_length_cm': round(sum(L) / len(L), 2),
                   'min_length_cm': round(min(L), 2), 'max_length_cm': round(max(L), 2),
                   'avg_weight_g': round(sum(W) / len(W), 1)}
            if key:
                out.update({'zh': SPECIES_NAME[key], 'sci': SPECIES_SCI[key],
                            'images': sum(1 for r in recs if any(d['species'] == key for d in r['detections']))})
            return out

        used_src = sorted({r['source'] for r in recs})
        return jsonify({
            'model': Path(REAL_MODEL_PATH).name, 'calib': calibs['_default'],
            'calibs': [calibs.get(s_, {**calibs['_default'], 'source': s_}) for s_ in used_src],
            'images': len(recs), 'labeled_images': len(labeled),
            'detections': len(dets), 'in_range': len(ok), 'out_of_range': len(dets) - len(ok),
            'avg_conf': round(sum(confs) / len(confs), 3) if confs else None,
            'avg_length_cm': round(sum(d['length_cm'] for d in ok) / len(ok), 2) if ok else None,
            'avg_weight_g': round(sum(d['weight_g'] for d in ok) / len(ok), 1) if ok else None,
            'black': summ([d for d in ok if d['species'] == 'black'], 'black'),
            'white': summ([d for d in ok if d['species'] == 'white'], 'white'),
            'precision': round(tp / (tp + fp), 3) if (tp + fp) else None,
            'recall': round(tp / (tp + fn), 3) if (tp + fn) else None,
            'mean_iou': round(sum(matched_ious) / len(matched_ious), 3) if matched_ious else None,
            'tp': tp, 'fp': fp, 'fn': fn,
            'histogram': _hist([d['length_cm'] for d in ok]),
            'species_info': species_info,
        }), 200
    except Exception as e:
        print(f"Real stats error: {e}")
        return jsonify({'error': str(e)}), 400


@app.route('/api/real-calib', methods=['GET', 'POST'])
def real_calib():
    """GET：預設校正 + 各來源校正。
    POST 三種用法：
      {auto: true}                          族群參考校正（每個資料來源中位體長對齊參考值，見 auto_calibrate）
      {depth_m, fov_h, source?}             直接設定機位（給 source 就只改該來源；不給改預設＝上傳照片用）
      {image_id, det_index, true_cm}        以一尾已知體長的魚反推該來源的深度（參考物校正法）
                                             深度 = 真實體長(m) × 焦距(px) / 魚身長(px)"""
    conn = sqlite3.connect(DB_PATH)
    try:
        def reply(extra=None):
            c = get_calibs(conn)
            return jsonify({**c['_default'], 'calibs': list(c.values()), **(extra or {})}), 200
        if request.method == 'GET':
            return reply()
        d = request.get_json() or {}
        if d.get('auto'):
            done = auto_calibrate(conn, float(d.get('target_cm', se.REF_MEDIAN_CM)))
            return reply({'auto': done})
        calibs = get_calibs(conn)
        source = d.get('source')
        method, note = 'manual', '手動設定機位'
        if d.get('true_cm') is not None and d.get('image_id') is not None:
            row = conn.execute(REAL_COLS + " WHERE id=?", (int(d['image_id']),)).fetchone()
            if not row:
                return jsonify({'error': 'image not found'}), 404
            source = row[10]
            fov = float(d.get('fov_h', (calibs.get(source) or calibs['_default'])['fov_h']))
            dets = _json.loads(row[7] or '[]')
            k = int(d.get('det_index', 0))
            if not (0 <= k < len(dets)):
                return jsonify({'error': 'det_index out of range'}), 400
            depth = float(d['true_cm']) / 100.0 * se.focal_length_px(row[9], fov) / det_length_px(dets[k])
            method, note = 'known_fish', f"以一尾實測 {float(d['true_cm'])} cm 的魚反推"
        else:
            base = calibs.get(source) or calibs['_default']
            fov = float(d.get('fov_h', base['fov_h']))
            depth = float(d.get('depth_m', base['depth_m']))
        if not (0.01 <= depth <= 50):
            return jsonify({'error': f'深度 {depth:.3f}m 不合理'}), 400
        if source and source not in ('_default', 'upload'):
            conn.execute("""INSERT OR REPLACE INTO real_calib (source, depth_m, fov_h, method, note, updated)
                            VALUES (?,?,?,?,?,?)""", (source, round(depth, 4), fov, method, note, datetime.now().timestamp()))
        else:
            conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('real_depth_m', ?)", (str(round(depth, 4)),))
            conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('real_fov_h', ?)", (str(fov),))
        conn.commit()
        return reply({'updated': source or '_default'})
    except Exception as e:
        return jsonify({'error': str(e)}), 400
    finally:
        conn.close()


@app.route('/api/species', methods=['GET'])
def species_api():
    """魚種資料：中文名、學名、異速生長參數、正常體長/體重範圍（Dashboard 顯示用）"""
    return jsonify({k: se.species_info(k) for k in ('black', 'white')}), 200


@app.route('/api/domain-gap', methods=['GET'])
def domain_gap():
    """跨域評估 2×2：每個 (訓練域, 測試域) 取最新一筆"""
    try:
        conn = sqlite3.connect(DB_PATH)
        rows = conn.execute("""
            SELECT train_domain, test_domain, model, precision, recall, map50, map50_95, n_images, timestamp
            FROM domain_gap WHERE id IN (
                SELECT MAX(id) FROM domain_gap GROUP BY train_domain, test_domain)
        """).fetchall()
        conn.close()
        cells = [{'train': r[0], 'test': r[1], 'model': r[2], 'precision': r[3], 'recall': r[4],
                  'map50': r[5], 'map50_95': r[6], 'n_images': r[7], 'timestamp': r[8]} for r in rows]
        # 自動解讀：合成訓練模型從合成測試 → 真實測試，mAP 掉多少 = domain gap
        get = {(c['train'], c['test']): c for c in cells}
        gap = None
        if ('sim', 'sim') in get and ('sim', 'real') in get and get[('sim', 'sim')]['map50']:
            a, b = get[('sim', 'sim')]['map50'], get[('sim', 'real')]['map50']
            gap = {'sim_on_sim': a, 'sim_on_real': b, 'drop': round(a - b, 4),
                   'drop_pct': round((a - b) / a * 100, 1)}
        return jsonify({'cells': cells, 'gap': gap}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 400


@app.route('/api/enhance', methods=['GET', 'POST'])
def enhance_setting():
    """水下增強設定。GET → {sim, real}；POST {sim?: mode, real?: mode}，mode ∈ off/auto/color/full"""
    if request.method == 'POST':
        d = request.get_json() or {}
        conn = sqlite3.connect(DB_PATH)
        for side in ('sim', 'real'):
            if d.get(side) in ENHANCE_MODES:
                conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (f'enhance_{side}', d[side]))
        conn.commit(); conn.close()
    return jsonify({'sim': get_enhance('sim'), 'real': get_enhance('real'), 'modes': ENHANCE_MODES}), 200


@app.route('/api/enhance-preview')
def enhance_preview():
    """回傳增強後的影像（JPEG），給 Dashboard「看增強後畫面」用。
    ?src=real&id=影像id 或 ?src=sim（最新虛擬端畫面）；?mode= 不給就用目前設定"""
    src = request.args.get('src', 'real')
    conn = sqlite3.connect(DB_PATH)
    if src == 'sim':
        row = conn.execute("SELECT file FROM sim_frames WHERE file != '' ORDER BY id DESC LIMIT 1").fetchone()
        path = SIM_DIR / row[0] if row else None
    else:
        row = conn.execute("SELECT file FROM real_images WHERE id=?", (int(request.args.get('id', 0)),)).fetchone()
        path = REAL_GALLERY / row[0] if row else None
    conn.close()
    if path is None or not path.exists():
        return jsonify({'error': 'image not found'}), 404
    mode = request.args.get('mode') or get_enhance(src if src == 'sim' else 'real')
    out, info = ue.enhance(cv2.imread(str(path)), mode if mode in ENHANCE_MODES else 'auto')
    ok, buf = cv2.imencode('.jpg', out, [cv2.IMWRITE_JPEG_QUALITY, 88])
    resp = app.response_class(buf.tobytes(), mimetype='image/jpeg')
    resp.headers['X-Enhance'] = _json.dumps(info)
    resp.headers['Access-Control-Expose-Headers'] = 'X-Enhance'
    return resp


@app.route('/real-img/<path:fname>')
def real_img(fname):
    return send_from_directory(REAL_GALLERY.resolve(), fname)


@app.route('/health', methods=['GET'])
def health_check():
    return jsonify({
        'status': 'ok', 'timestamp': datetime.now().isoformat(),
        'yolo_model_loaded': yolo_model is not None,
        'sim_model': Path(YOLO_MODEL_PATH).name,
        'real_model': Path(REAL_MODEL_PATH).name,
        'real_classes': list(real_model.names.values()) if real_model is not None else None,
        'database': str(DB_PATH.exists())
    }), 200


if __name__ == "__main__":
    disable_console_quickedit()
    print("Starting 魚隻體型估測系統 Backend（虛擬端 + 真實端）...")
    print("APIs（虛擬端）:")
    print("  POST /api/yolo-detect     YOLOv8 偵測 Unity 畫面（引擎深度 → 體長體重）")
    print("  GET  /api/sim-latest      最新虛擬端畫面（Dashboard）")
    print("  POST /api/size-estimate   Unity 批次送框寬高+深度+真值")
    print("  GET  /api/size-stats      體型統計（Dashboard 主資料來源）")
    print("  GET  /api/size-logs       最近體型估測日誌")
    print("APIs（真實端 / 跨域）:")
    print("  POST /api/real-detect     上傳真魚照片即時偵測")
    print("  GET  /api/real-gallery    真實端影像 + 偵測/標註框")
    print("  GET  /api/real-stats      真實端 Precision/Recall、體長")
    print("  GET/POST /api/real-calib  真實端相機校正")
    print("  GET  /api/domain-gap      跨域評估 2x2")
    print("  GET  /api/species         魚種學名與正常範圍")
    print("  GET/POST /api/enhance     水下增強模式")
    print("APIs（批次實驗）:")
    print("  GET/POST /api/batch/command   開始 / 停止批次實驗")
    print("  GET  /api/batch/results       每批真值 vs 估測（現場監測站也讀這支）")
    print("APIs（水質）:")
    print("  GET/POST /api/water           水質讀值（監測站送入 / 儀表板查詢）")
    print("  GET  /health              健康檢查")
    print()
    with _init_lock:                          # 先載入模型再開始接請求（Unity 第一張畫面不用等）
        init_system()
        app.initialized = True
    # debug=False：避免 Flask 重新載入器開第二個行程、把 YOLO 模型載兩次（吃兩倍記憶體）
    app.run(debug=False, threaded=True, port=5000, host='0.0.0.0')