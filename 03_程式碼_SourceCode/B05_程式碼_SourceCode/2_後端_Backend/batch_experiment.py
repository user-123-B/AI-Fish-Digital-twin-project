# ============================================================================
# 檔案 File：batch_experiment.py
# 中文：批次實驗模組（本專題核心）：記錄每一批的真值與樣本，依信心度篩選、姿態校正、中位數彙整算出整批體長體重並與真值比較
# English: Batch-experiment module (core method): stores ground truth and samples per batch, applies confidence filtering, pose correction and median aggregation, and compares with ground truth
# 執行／位置 Usage：由 03_flask_backend.py 匯入
# ============================================================================
"""
批次實驗：一次估出「一整批魚」的體型（本專題核心問題）

問題：不撈魚，只用一支攝影機的影像，能不能估出一整池（一批）吳郭魚的
      平均體長、平均體重與大小分布？
方法：YOLOv8 一張影像框出所有魚 → 姿態篩選（框高/框寬，只量側面魚）
      → 針孔相機幾何算體長 → 異速生長 W = a·L^b 算體重 → 整批彙整（排除超出魚種正常範圍的無效估測後取平均）
驗證：Unity 依設定產生一批「大小不一、真值已知」的魚，比對估測與真實的整批統計。

流程（Dashboard「批次實驗」分頁按「開始」）：
  Dashboard  POST /api/batch/command {cmd:'start'}      → 存下指令與實驗計畫
  Unity      GET  /api/batch/command（每 2 秒輪詢）      → 取得計畫，逐批重新生成魚群
  Unity      POST /api/batch/start  {name, fish:[真值]}  → 開始一批（暖機 warmup 秒後才收樣本）
  YOLO       /api/yolo-detect、/api/size-estimate      → 自動把該批的估測樣本記到 batch_samples
  Unity      POST /api/batch/end                        → 結束一批
  Dashboard  GET  /api/batch/results                    → 每批：真實 vs 估測（體長、體重、分布）
"""
import json
import sqlite3
from datetime import datetime

import numpy as np
from flask import jsonify, request

import size_estimator as se

# 預設實驗計畫：不同體型批次 + 高密度批（遮擋較多）。可在 Dashboard 修改每批秒數。
DEFAULT_PLAN = [
    {'name': '小型魚批', 'count': 40, 'mean_cm': 20.0, 'sd_cm': 2.0},
    {'name': '中型魚批', 'count': 40, 'mean_cm': 26.0, 'sd_cm': 2.5},
    {'name': '大型魚批', 'count': 40, 'mean_cm': 31.0, 'sd_cm': 2.5},
    {'name': '混合魚批', 'count': 40, 'mean_cm': 26.0, 'sd_cm': 5.0},
    {'name': '高密度批', 'count': 100, 'mean_cm': 26.0, 'sd_cm': 2.5},
]
DEFAULT_SECONDS = 60
DEFAULT_WARMUP = 5

# 姿態篩選：YOLO 框高/框寬（吳郭魚正側面約 0.40–0.50；YOLO 框比魚身略鬆，放寬一點）
ASPECT_MIN, ASPECT_MAX = 0.36, 0.56
HIST_BINS = list(range(12, 42, 2))

_db = None


def init(db_path):
    """建表（沿用主資料庫）"""
    global _db
    _db = db_path
    conn = sqlite3.connect(_db)
    conn.execute("""CREATE TABLE IF NOT EXISTS batch_runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id TEXT,              -- 同一次「開始批次實驗」的所有批共用
        idx INTEGER, total INTEGER,
        name TEXT, n_fish INTEGER, mean_cm REAL, sd_cm REAL,
        started REAL, collect_from REAL, ended REAL,
        truth TEXT,               -- JSON [{species, true_cm}]（每尾魚的真實體長）
        status TEXT               -- running / done / stopped
    )""")
    conn.execute("""CREATE TABLE IF NOT EXISTS batch_samples (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        batch_id INTEGER, ts REAL,
        method TEXT,              -- 'yolo'（YOLOv8 偵測框）或 'engine'（引擎投影框，理想框對照）
        species TEXT, bbox_w REAL, bbox_h REAL, aspect REAL, depth_m REAL,
        length_cm REAL, weight_g REAL, true_cm REAL, conf REAL, side INTEGER
    )""")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_bs_batch ON batch_samples(batch_id, method)")
    conn.execute("""CREATE TABLE IF NOT EXISTS batch_frames (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        batch_id INTEGER, ts REAL,
        n_gt INTEGER,             -- 畫面中的魚（引擎投影，真值）
        n_det INTEGER,            -- YOLOv8 偵測框數
        n_matched INTEGER,        -- 偵測框配對到真魚（IoU ≥ 0.3）
        n_side INTEGER,           -- 畫面中「側面」的魚
        n_side_matched INTEGER    -- 側面魚中被偵測到的
    )""")
    cols = [r[1] for r in conn.execute("PRAGMA table_info(batch_runs)")]
    if 'rep' not in cols:
        conn.execute("ALTER TABLE batch_runs ADD COLUMN rep INTEGER DEFAULT 1")
    conn.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")
    conn.commit(); conn.close()


def _set(conn, k, v):
    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (k, v))


def _get(conn, k, default=None):
    r = conn.execute("SELECT value FROM settings WHERE key=?", (k,)).fetchone()
    return r[0] if r else default


def active_batch(conn):
    """正在收樣本的批（已過暖機）；沒有回 None"""
    r = conn.execute("SELECT id, collect_from FROM batch_runs WHERE status='running' ORDER BY id DESC LIMIT 1").fetchone()
    if r and datetime.now().timestamp() >= (r[1] or 0):
        return r[0]
    return None


def record_frame(n_gt, n_det, n_matched, n_side, n_side_matched):
    """每幀 YOLOv8 偵測率（批次進行中才記錄）：看遮擋、密度對偵測的影響"""
    if not _db:
        return
    conn = sqlite3.connect(_db)
    try:
        bid = active_batch(conn)
        if bid is None:
            return
        conn.execute("INSERT INTO batch_frames (batch_id, ts, n_gt, n_det, n_matched, n_side, n_side_matched) VALUES (?,?,?,?,?,?,?)",
                     (bid, datetime.now().timestamp(), n_gt, n_det, n_matched, n_side, n_side_matched))
        conn.commit()
    finally:
        conn.close()


def record(samples, method):
    """主程式在 /api/yolo-detect、/api/size-estimate 算完體長後呼叫；批次進行中才記錄。
    samples: [{species, bbox_w, bbox_h, depth_m, length_cm, weight_g, true_cm, conf, side}]"""
    if not _db or not samples:
        return 0
    conn = sqlite3.connect(_db)
    try:
        bid = active_batch(conn)
        if bid is None:
            return 0
        ts = datetime.now().timestamp()
        n = 0
        for s in samples:
            if not s.get('length_cm') or not s.get('bbox_w'):
                continue
            asp = (s.get('bbox_h') or 0) / s['bbox_w'] if s['bbox_w'] else None
            conn.execute("""INSERT INTO batch_samples (batch_id, ts, method, species, bbox_w, bbox_h, aspect, depth_m,
                            length_cm, weight_g, true_cm, conf, side) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                         (bid, ts, method, s.get('species'), s['bbox_w'], s.get('bbox_h'), asp, s.get('depth_m'),
                          s['length_cm'], s.get('weight_g'), s.get('true_cm'), s.get('conf'),
                          None if s.get('side') is None else int(bool(s['side']))))
            n += 1
        conn.commit()
        return n
    finally:
        conn.close()


# ---------------------------------------------------------------- 統計
def _trim_mean(v, p=0.1):
    v = np.sort(np.asarray(v, float))
    k = int(len(v) * p)
    return float(v[k:len(v) - k].mean()) if len(v) > 2 * k else float(v.mean())


def _hist_pct(v):
    if not len(v):
        return [0] * (len(HIST_BINS) - 1)
    h, _ = np.histogram(np.clip(v, HIST_BINS[0], HIST_BINS[-1] - 1e-6), bins=HIST_BINS)
    return [round(float(x) * 100 / len(v), 1) for x in h]


# ---------------------------------------------------------------- 本方法：誤差來源與解決（本題核心）
# 實驗發現 YOLOv8 框直接換算體長，整批平均誤差約 6–20%，原因有三：
#   1. 低信心度的框：多半是兩尾魚重疊被框成一個、或只框到半尾 → 框寬不等於一尾魚的體長
#   2. 魚的姿態：魚斜對鏡頭時框變窄（低估）；框太扁時多含尾鰭或重疊（高估）→ 框「高÷寬」可反映姿態
#   3. 少數離群估測（遮擋、框錯）會把整批平均拉偏
# 解法（校正參數只用第 1 輪「校正組」學，第 2、3 輪「測試組」驗證，避免自己驗自己）：
#   1. 信心度篩選：門檻用校正組「留一批交叉驗證」挑（候選 0.25～0.8）
#   2. 姿態校正：體長 × (c0 + c1·框高寬比 + c2·ln 框寬)，用校正組以穩健迴歸（Huber）擬合
#   3. 穩健彙整：整批代表體長取「中位數」；平均體重由代表體長以 W = a·L^b 換算
CORR_MIN, CORR_MAX = 0.36, 0.80        # 量測的框高寬比範圍（超出代表魚幾乎正對 / 背對鏡頭，不量）
CONF_CANDIDATES = (0.25, 0.4, 0.5, 0.6, 0.7, 0.8)


def get_corr(conn):
    raw = _get(conn, 'pose_corr')
    try:
        return json.loads(raw) if raw else None
    except Exception:
        return None


def _samples(conn, bid, method='yolo'):
    """[(length_cm, aspect, bbox_w, true_cm, conf, species)]"""
    return conn.execute("""SELECT length_cm, COALESCE(aspect, 0), bbox_w, true_cm, COALESCE(conf, 0), species
                           FROM batch_samples WHERE batch_id=? AND method=?""", (bid, method)).fetchall()


def _feat(a, w):
    return np.c_[np.ones(len(a)), a, np.log(np.maximum(w, 1.0))]


def _huber(X, y, it=30):
    b = np.linalg.lstsq(X, y, rcond=None)[0]
    for _ in range(it):
        r = y - X @ b
        sc = 1.4826 * np.median(np.abs(r)) + 1e-9
        w = np.minimum(1.0, 1.345 * sc / np.maximum(np.abs(r), 1e-9))
        b = np.linalg.lstsq(X * np.sqrt(w)[:, None], y * np.sqrt(w), rcond=None)[0]
    return b


def _fit(arr, conf_min):
    a = arr[(arr[:, 1] >= CORR_MIN) & (arr[:, 1] <= CORR_MAX) & (arr[:, 4] >= conf_min) & (arr[:, 3] > 0)]
    if len(a) < 20:
        return None, a
    return _huber(_feat(a[:, 1], a[:, 2]), a[:, 3] / a[:, 0]), a


def _apply(coef, arr):
    return arr[:, 0] * np.clip(_feat(arr[:, 1], arr[:, 2]) @ coef, 0.5, 2.0)


def fit_corr(conn, run_id, reps=(1,)):
    """用校正組（預設第 1 輪）選信心度門檻、擬合姿態校正，存到 settings['pose_corr']"""
    rows = conn.execute(f"SELECT id, truth FROM batch_runs WHERE run_id=? AND status='done' AND COALESCE(rep,1) IN "
                        f"({','.join('?' * len(reps))}) ORDER BY id", (run_id, *reps)).fetchall()
    data = []
    for bid, truth in rows:
        arr = np.array([r[:5] for r in _samples(conn, bid)], float).reshape(-1, 5)
        tl = np.mean([f['true_cm'] for f in json.loads(truth or '[]')] or [np.nan])
        data.append((arr, tl))
    if len(data) < 2:
        return None
    # 1) 信心度門檻：留一批交叉驗證（用其他批學校正、預測被留下那一批的整批中位體長）
    cv = {}
    for c in CONF_CANDIDATES:
        errs = []
        for k in range(len(data)):
            coef, _ = _fit(np.vstack([d[0] for j, d in enumerate(data) if j != k]), c)
            arr, tl = data[k]
            t = arr[(arr[:, 1] >= CORR_MIN) & (arr[:, 1] <= CORR_MAX) & (arr[:, 4] >= c)]
            errs.append(abs(np.median(_apply(coef, t)) / tl - 1) if coef is not None and len(t) >= 10 else 1.0)
        cv[c] = float(np.mean(errs))
    best = min(cv, key=cv.get)
    coef, used = _fit(np.vstack([d[0] for d in data]), best)
    if coef is None:
        return None
    res = np.log(_apply(coef, used) / used[:, 3])
    corr = {'conf_min': best, 'c0': round(float(coef[0]), 4), 'c1': round(float(coef[1]), 4), 'c2': round(float(coef[2]), 4),
            'amin': CORR_MIN, 'amax': CORR_MAX, 'run_id': run_id, 'reps': list(reps), 'n': int(len(used)),
            'sigma': round(float(1.4826 * np.median(np.abs(res - np.median(res)))), 4),
            'cv_by_conf': {str(k): round(v * 100, 2) for k, v in cv.items()}}
    _set(conn, 'pose_corr', json.dumps(corr)); conn.commit()
    return corr


# 方法代號：比較「每一步解決了多少誤差」
#   raw      YOLOv8 框全部量、整批取平均（原始做法）
#   conf     + 信心度篩選
#   pose     + 信心度篩選 + 姿態校正
#   yolo_corr 本方法 = + 信心度篩選 + 姿態校正 + 中位數穩健彙整
#   engine   引擎理想框（上限參考）
#   yolo     舊版：固定框高寬比 0.36–0.56 篩選
def batch_stats(conn, row, method='yolo', amin=ASPECT_MIN, amax=ASPECT_MAX, corr=None):
    bid, run_id, idx, total, name, n_fish, mean_cm, sd_cm, started, collect_from, ended, truth, status = row[:13]
    rep_no = row[13] if len(row) > 13 and row[13] else 1
    fish = json.loads(truth or '[]')
    t_len = np.array([f['true_cm'] for f in fish], float)
    t_wt = np.array([se.estimate_weight_g(f['true_cm'], se.species_of(f.get('species', ''))) for f in fish], float)
    if method in ('conf', 'pose', 'yolo_corr') and corr is None:
        corr = get_corr(conn)
    src = 'engine' if method == 'engine' else 'yolo'
    raw = _samples(conn, bid, src)
    arr = np.array([r[:5] for r in raw], float).reshape(-1, 5)
    spc = [se.species_of(r[5] or '') for r in raw]
    agg = 'mean'
    if method == 'raw':
        amin, amax, cmin = 0.0, 99.0, 0.0
    elif method in ('conf', 'pose', 'yolo_corr'):
        if not corr:
            return batch_stats(conn, row, 'raw')
        amin, amax, cmin = corr['amin'], corr['amax'], corr['conf_min']
        if method in ('pose', 'yolo_corr'):
            arr[:, 0] = arr[:, 0] * np.clip(_feat(arr[:, 1], arr[:, 2]) @ np.array([corr['c0'], corr['c1'], corr['c2']]), 0.5, 2.0)
        if method == 'yolo_corr':
            agg = 'median'
    else:
        cmin = 0.0
    rng = np.array([se.SPECIES.get(s_, se.SPECIES['default'])['L_range'] for s_ in spc], float).reshape(-1, 2)
    keep = ((arr[:, 1] >= amin) & (arr[:, 1] <= amax) & (arr[:, 4] >= cmin) &
            (arr[:, 0] >= rng[:, 0]) & (arr[:, 0] <= rng[:, 1])) if len(arr) else np.zeros(0, bool)
    v = arr[keep]
    vs = [s_ for s_, k in zip(spc, keep) if k]
    fr = conn.execute("""SELECT COUNT(*), SUM(n_gt), SUM(n_det), SUM(n_matched), SUM(n_side), SUM(n_side_matched)
                         FROM batch_frames WHERE batch_id=?""", (bid,)).fetchone()
    det = None
    if fr and fr[0]:
        det = {'frames': fr[0], 'recall_pct': round(100 * (fr[3] or 0) / fr[1], 1) if fr[1] else None,
               'side_recall_pct': round(100 * (fr[5] or 0) / fr[4], 1) if fr[4] else None,
               'precision_pct': round(100 * (fr[3] or 0) / fr[2], 1) if fr[2] else None,
               'fish_per_frame': round((fr[1] or 0) / fr[0], 1)}
    out = {'id': bid, 'run_id': run_id, 'idx': idx, 'total': total, 'name': name, 'status': status, 'rep': rep_no,
           'corr': corr if method in ('conf', 'pose', 'yolo_corr') else None, 'detect': det,
           'n_fish': n_fish, 'set_mean_cm': mean_cm, 'set_sd_cm': sd_cm, 'started': started, 'ended': ended,
           'method': method, 'n_samples_raw': int(len(arr)), 'n_samples': int(len(v)),
           'pose_keep_pct': round(100 * len(v) / len(arr), 1) if len(arr) else None,
           'true': {'mean_len': round(float(t_len.mean()), 2) if len(t_len) else None,
                    'sd_len': round(float(t_len.std()), 2) if len(t_len) else None,
                    'mean_wt': round(float(t_wt.mean()), 1) if len(t_wt) else None,
                    'total_kg': round(float(t_wt.sum()) / 1000, 2) if len(t_wt) else None,
                    'hist': _hist_pct(t_len)},
           'est': None, 'err': None, 'hist_bins': HIST_BINS}
    if len(v) >= 5:
        L = v[:, 0]
        if agg == 'median':
            rep_len = float(np.median(L))
            mean_wt = float(np.mean([se.estimate_weight_g(rep_len, s_) for s_ in vs]))   # 代表體長換算（依魚種比例）
        else:
            rep_len = float(L.mean())
            mean_wt = float(np.mean([se.estimate_weight_g(l, s_) for l, s_ in zip(L, vs)]))
        est = {'mean_len': round(rep_len, 2), 'median_len': round(float(np.median(L)), 2),
               'sd_len': round(float(np.std(L)), 2), 'mean_wt': round(mean_wt, 1), 'hist': _hist_pct(L), 'agg': agg}
        if len(t_len):
            est['total_kg'] = round(est['mean_wt'] * len(t_len) / 1000, 2)   # 以實際尾數換算總重（計數是另一個問題）
        out['est'] = est
        if len(t_len):
            tp = np.array(out['true']['hist']); ep = np.array(est['hist'])
            per = v[v[:, 3] > 0]
            out['err'] = {
                'len_pct': round((est['mean_len'] / out['true']['mean_len'] - 1) * 100, 2),
                'len_cm': round(est['mean_len'] - out['true']['mean_len'], 2),
                'wt_pct': round((est['mean_wt'] / out['true']['mean_wt'] - 1) * 100, 2),
                'wt_g': round(est['mean_wt'] - out['true']['mean_wt'], 1),
                'overlap_pct': round(float(np.minimum(tp, ep).sum()), 1),       # 分布重疊度（100 = 完全一樣）
                'sample_mape': round(float(np.mean(np.abs(per[:, 0] / per[:, 3] - 1)) * 100), 2) if len(per) else None,
            }
    return out


# ---------------------------------------------------------------- 路由
def register(app):
    @app.route('/api/batch/command', methods=['GET', 'POST'])
    def batch_command():
        conn = sqlite3.connect(_db)
        try:
            if request.method == 'POST':           # Dashboard：開始 / 停止
                d = request.get_json(silent=True) or {}
                cmd = d.get('cmd')
                if cmd == 'start':
                    base = d.get('plan') or DEFAULT_PLAN
                    reps = max(1, int(d.get('repeats', 1)))
                    plan = [dict(b, rep=r + 1) for r in range(reps) for b in base]   # 每輪跑完全部批次，再跑下一輪
                    secs = int(d.get('seconds', DEFAULT_SECONDS))
                    payload = {'command': 'start', 'run_id': datetime.now().strftime('%m%d_%H%M%S'),
                               'seconds': secs, 'warmup': int(d.get('warmup', DEFAULT_WARMUP)), 'plan': plan}
                    _set(conn, 'batch_cmd', json.dumps(payload, ensure_ascii=False))
                elif cmd == 'stop':
                    _set(conn, 'batch_cmd', json.dumps({'command': 'stop'}))
                    conn.execute("UPDATE batch_runs SET status='stopped', ended=? WHERE status='running'",
                                 (datetime.now().timestamp(),))
                else:
                    return jsonify({'error': "cmd 需為 'start' 或 'stop'"}), 400
                conn.commit()
                return jsonify({'status': 'ok', 'queued': cmd}), 200
            # Unity 輪詢：取走指令（只取一次）
            raw = _get(conn, 'batch_cmd')
            if raw:
                conn.execute("DELETE FROM settings WHERE key='batch_cmd'"); conn.commit()
                return raw, 200, {'Content-Type': 'application/json'}
            return jsonify({'command': ''}), 200
        finally:
            conn.close()

    @app.route('/api/batch/start', methods=['POST'])
    def batch_start():
        d = request.get_json(silent=True) or {}
        now = datetime.now().timestamp()
        fish = d.get('fish', [])
        conn = sqlite3.connect(_db)
        conn.execute("UPDATE batch_runs SET status='stopped', ended=? WHERE status='running'", (now,))
        cur = conn.execute("""INSERT INTO batch_runs (run_id, idx, total, name, n_fish, mean_cm, sd_cm, started,
                              collect_from, truth, status, rep) VALUES (?,?,?,?,?,?,?,?,?,?, 'running', ?)""",
                           (d.get('run_id', ''), d.get('idx', 0), d.get('total', 0), d.get('name', ''), len(fish),
                            d.get('mean_cm'), d.get('sd_cm'), now, now + float(d.get('warmup', DEFAULT_WARMUP)),
                            json.dumps(fish), int(d.get('rep', 1) or 1)))
        conn.commit(); bid = cur.lastrowid; conn.close()
        print(f"[批次實驗] 開始 {d.get('name')}（{len(fish)} 尾）")
        return jsonify({'status': 'ok', 'batch_id': bid}), 200

    @app.route('/api/batch/end', methods=['POST'])
    def batch_end():
        now = datetime.now().timestamp()
        conn = sqlite3.connect(_db)
        last = conn.execute("SELECT run_id, idx, total FROM batch_runs WHERE status='running' ORDER BY id DESC LIMIT 1").fetchone()
        conn.execute("UPDATE batch_runs SET status='done', ended=? WHERE status='running'", (now,))
        conn.commit()
        if last and last[1] and last[2] and last[1] >= last[2]:      # 整次實驗跑完 → 用第 1 輪自動做校正
            try:
                c = fit_corr(conn, last[0], (1,))
                print(f"[批次實驗] 校正完成：{c}")
            except Exception as e:
                print(f"[批次實驗] 校正失敗：{e}")
        conn.close()
        return jsonify({'status': 'ok'}), 200

    @app.route('/api/batch/calibrate', methods=['POST'])
    def batch_calibrate():
        """用某次實驗的第 1 輪（校正組）擬合姿態校正：{run: 'latest'|run_id, reps:[1]}"""
        d = request.get_json(silent=True) or {}
        conn = sqlite3.connect(_db)
        try:
            run = d.get('run', 'latest')
            if run == 'latest':
                r = conn.execute("SELECT run_id FROM batch_runs ORDER BY id DESC LIMIT 1").fetchone()
                run = r[0] if r else None
            corr = fit_corr(conn, run, tuple(d.get('reps', [1]))) if run else None
            return jsonify({'status': 'ok' if corr else 'not_enough_data', 'corr': corr}), 200
        finally:
            conn.close()

    @app.route('/api/batch/results', methods=['GET'])
    def batch_results():
        """?run=latest|all|<run_id>  &method=yolo_corr(本方法)|raw|conf|pose|engine|yolo  &amin=&amax="""
        run = request.args.get('run', 'latest')
        method = request.args.get('method', 'yolo_corr')
        amin = float(request.args.get('amin', ASPECT_MIN)); amax = float(request.args.get('amax', ASPECT_MAX))
        conn = sqlite3.connect(_db)
        try:
            runs = [r[0] for r in conn.execute(
                "SELECT run_id FROM batch_runs GROUP BY run_id ORDER BY MAX(id) DESC").fetchall()]
            q = "SELECT id, run_id, idx, total, name, n_fish, mean_cm, sd_cm, started, collect_from, ended, truth, status, rep FROM batch_runs"
            args = ()
            if run == 'latest' and runs:
                q += " WHERE run_id=?"; args = (runs[0],)
            elif run not in ('latest', 'all'):
                q += " WHERE run_id=?"; args = (run,)
            rows = conn.execute(q + " ORDER BY id", args).fetchall()
            corr = None
            if method in ('conf', 'pose', 'yolo_corr') and rows:
                corr = get_corr(conn)
                if not corr or corr.get('run_id') != rows[-1][1]:       # 這次實驗還沒校正 → 用它的第 1 輪校正
                    corr = fit_corr(conn, rows[-1][1], (1,)) or corr
            batches = [batch_stats(conn, r, method, amin, amax, corr) for r in rows]
            running = next((b for b in batches if b['status'] == 'running'), None)
            ok = [b for b in batches if b['err']]
            if any((b['rep'] or 1) > 1 for b in ok):        # 有測試組時，摘要只算測試組（第 1 輪是校正組）
                ok = [b for b in ok if (b['rep'] or 1) > 1]
            summary = None
            if ok:
                summary = {'n_batches': len(ok),
                           'len_abs_pct': round(float(np.mean([abs(b['err']['len_pct']) for b in ok])), 2),
                           'wt_abs_pct': round(float(np.mean([abs(b['err']['wt_pct']) for b in ok])), 2),
                           'overlap_pct': round(float(np.mean([b['err']['overlap_pct'] for b in ok])), 1)}
            return jsonify({'runs': runs, 'batches': batches, 'running': running, 'summary': summary,
                            'method': method, 'aspect': [amin, amax], 'now': datetime.now().timestamp(),
                            'default_plan': DEFAULT_PLAN, 'default_seconds': DEFAULT_SECONDS}), 200
        finally:
            conn.close()
