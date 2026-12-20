# ============================================================================
# 檔案 File：water_quality.py
# 中文：水質資料（後端）：接收現場監測站送來的水質讀值、存入資料庫、提供儀表板查詢；監測站沒開時由後端自己模擬
# English: Water quality (backend): receives readings from the field station, stores them, serves the dashboard; simulates readings when the station is offline
# 執行／位置 Usage：03_flask_backend.py 啟動時 wq.init(DB_PATH)、wq.register(app)
# ============================================================================
"""水質資料（溶氧 DO、pH、水溫、濁度、TDS）。

資料流：
  現場監測站（樹莓派）每 10 秒讀一次水質（目前為模擬感測器）→ POST /api/water → 本模組存入 water_quality 資料表
  儀表板 GET /api/water → 最新讀值、判斷結果、最近 N 分鐘趨勢
  監測站沒開（30 秒內沒收到資料）時，後端自己每 10 秒產生一筆模擬讀值（來源標示「後端模擬」），儀表板照樣有資料可看

判斷規則與監測站 devices/water.py 相同（吳郭魚常見養殖建議）：
  溶氧 < 3 mg/L、pH < 6.0 或 > 9.0、水溫 < 16 或 > 36 °C → 危險（停餵）
  溶氧 3～5、pH 6.0～6.5 / 8.5～9.0、水溫 16～22 / 32～36 °C、濁度 > 50 NTU、TDS > 1000 ppm → 注意
"""

import math
import random
import sqlite3
import threading
import time

from flask import jsonify, request

SENSORS = [
    ('do_mgl', '溶氧', 'mg/L', 1),
    ('ph', 'pH', '', 2),
    ('temp_c', '水溫', '°C', 1),
    ('turbidity_ntu', '濁度', 'NTU', 0),
    ('tds_ppm', 'TDS', 'ppm', 0),
]
LIMITS = {                     # (危險下限, 注意下限, 注意上限, 危險上限)
    'do_mgl': (3.0, 5.0, None, None),
    'ph': (6.0, 6.5, 8.5, 9.0),
    'temp_c': (16.0, 22.0, 32.0, 36.0),
    'turbidity_ntu': (None, None, 50.0, None),
    'tds_ppm': (None, None, 1000.0, None),
}
RANGE_TEXT = {'do_mgl': '≥ 5 mg/L', 'ph': '6.5～8.5', 'temp_c': '22～32 °C', 'turbidity_ntu': '≤ 50 NTU', 'tds_ppm': '≤ 1000 ppm'}
ADVICE = {
    'do_mgl': ('溶氧不足，魚會浮頭缺氧：立即開增氧機，暫停投餵', '溶氧偏低：注意增氧，避免傍晚與清晨缺氧'),
    'ph': ('pH 超出安全範圍：暫停投餵，檢查水色並換水', 'pH 偏離適合範圍：留意水色與藻類'),
    'temp_c': ('水溫過低或過高：魚幾乎不吃，暫停投餵', '水溫偏離適溫：魚食慾下降，投餵量減半'),
    'turbidity_ntu': (None, '水質混濁：建議部分換水'),
    'tds_ppm': (None, '溶解物偏高：建議部分換水'),
}
SCENARIOS = {
    'normal': ('正常', {}),
    'low_do': ('溶氧不足', {'do_mgl': 2.2}),
    'ph_high': ('pH 過高', {'ph': 9.3}),
    'cold': ('水溫偏低', {'temp_c': 19.0}),
    'turbid': ('水質混濁', {'turbidity_ntu': 85.0}),
}
NOISE = {'do_mgl': 0.08, 'ph': 0.02, 'temp_c': 0.05, 'turbidity_ntu': 0.8, 'tds_ppm': 3.0}
INTERVAL = 10                  # 模擬讀值週期（秒）
STATION_TIMEOUT = 30           # 這麼久沒收到監測站資料，就由後端自己模擬
KEEP_DAYS = 7

DB_PATH = None
_lock = threading.Lock()
_scenario = 'normal'
_sim = {}
_last_station = 0.0            # 最後一次收到監測站資料的時間


def init(db_path, start_sim=True):
    """建立資料表，並啟動「監測站沒開時的後端模擬」背景執行緒。"""
    global DB_PATH
    DB_PATH = db_path
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
    CREATE TABLE IF NOT EXISTS water_quality (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ts REAL NOT NULL,
        station TEXT,
        do_mgl REAL, ph REAL, temp_c REAL, turbidity_ntu REAL, tds_ppm REAL,
        source TEXT,
        status TEXT
    )""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_wq_ts ON water_quality(ts)")
    conn.commit()
    conn.close()
    if start_sim:
        threading.Thread(target=_sim_loop, name='water-sim', daemon=True).start()


# ---------------------------------------------------------------- 判斷
def _level(key, v):
    if v is None:
        return 'ok'
    dlo, wlo, whi, dhi = LIMITS[key]
    if (dlo is not None and v < dlo) or (dhi is not None and v > dhi):
        return 'danger'
    if (wlo is not None and v < wlo) or (whi is not None and v > whi):
        return 'warn'
    return 'ok'


def evaluate(r):
    if not r:
        return None
    rank = {'ok': 0, 'warn': 1, 'danger': 2}
    items, worst, factor, advice = [], 'ok', 1.0, []
    for k, name, unit, _ in SENSORS:
        v = r.get(k)
        lv = _level(k, v)
        msg = (ADVICE[k][0 if lv == 'danger' else 1] or ADVICE[k][1]) if lv != 'ok' else ''
        if msg:
            advice.append(msg)
        if k == 'temp_c' and lv == 'warn':
            factor = 0.5
        if rank[lv] > rank[worst]:
            worst = lv
        items.append({'key': k, 'name': name, 'unit': unit, 'value': v, 'level': lv, 'range': RANGE_TEXT[k], 'msg': msg})
    stop = worst == 'danger'
    return {'status': worst, 'label': {'ok': '水質正常', 'warn': '水質注意', 'danger': '水質異常'}[worst],
            'items': items, 'feed_factor': 0.0 if stop else factor, 'stop_feed': stop,
            'advice': '；'.join(advice) if advice else '各項水質都在安全範圍內'}


# ---------------------------------------------------------------- 模擬（監測站沒開時）
def simulate(now=None, rng=random):
    t = time.localtime(now or time.time())
    s = math.sin(2 * math.pi * (t.tm_hour + t.tm_min / 60 - 9) / 24)
    target = {'do_mgl': 6.4 + 1.5 * s, 'ph': 7.6 + 0.35 * s, 'temp_c': 28.0 + 1.3 * s, 'turbidity_ntu': 18.0, 'tds_ppm': 420.0}
    with _lock:
        target.update(SCENARIOS[_scenario][1])
        if not _sim:
            _sim.update(target)
        for k, _, _, d in SENSORS:
            _sim[k] += 0.35 * (target[k] - _sim[k]) + rng.gauss(0, NOISE[k])
        out = {k: round(max(0.0, _sim[k]), d) for k, _, _, d in SENSORS}
    return out


def _insert(r, station, source):
    ev = evaluate(r)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("INSERT INTO water_quality (ts, station, do_mgl, ph, temp_c, turbidity_ntu, tds_ppm, source, status) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                 (time.time(), station, *(r.get(k) for k, _, _, _ in SENSORS), source, ev['status']))
    conn.commit()
    conn.close()
    return ev


def _sim_loop():
    n = 0
    while True:
        time.sleep(INTERVAL)
        try:
            if time.time() - _last_station > STATION_TIMEOUT:
                _insert(simulate(), 'backend', 'sim')
            n += 1
            if n % 60 == 0:
                conn = sqlite3.connect(DB_PATH)
                conn.execute("DELETE FROM water_quality WHERE ts < ?", (time.time() - KEEP_DAYS * 86400,))
                conn.commit()
                conn.close()
        except Exception as e:
            print('[water] 模擬讀值失敗：', e)


# ---------------------------------------------------------------- 查詢
COLS = ['ts', 'station', 'do_mgl', 'ph', 'temp_c', 'turbidity_ntu', 'tds_ppm', 'source', 'status']


def _row(r):
    d = dict(zip(COLS, r))
    d['time'] = time.strftime('%m-%d %H:%M:%S', time.localtime(d['ts']))
    return d


def query(minutes=60, max_points=240):
    conn = sqlite3.connect(DB_PATH)
    last = conn.execute(f"SELECT {', '.join(COLS)} FROM water_quality ORDER BY ts DESC LIMIT 1").fetchone()
    rows = conn.execute(f"SELECT {', '.join(COLS)} FROM water_quality WHERE ts >= ? ORDER BY ts",
                        (time.time() - minutes * 60,)).fetchall()
    conn.close()
    if len(rows) > max_points:
        step = len(rows) / max_points
        rows = [rows[int(i * step)] for i in range(max_points - 1)] + [rows[-1]]   # 一定保留最新一筆
    latest = _row(last) if last else None
    return latest, [_row(r) for r in rows]


def register(app):
    @app.route('/api/water', methods=['GET', 'POST'])
    def api_water():
        """POST：現場監測站送來一筆水質讀值。GET：最新讀值、判斷、最近 N 分鐘趨勢（?minutes=60）。"""
        global _last_station
        if request.method == 'POST':
            d = request.get_json(silent=True) or {}
            r = {}
            for k, _, _, _ in SENSORS:
                try:
                    r[k] = None if d.get(k) is None else float(d[k])
                except (TypeError, ValueError):
                    return jsonify({'ok': False, 'message': f'{k} 必須是數字'}), 400
            if all(v is None for v in r.values()):
                return jsonify({'ok': False, 'message': '沒有任何水質數值'}), 400
            _last_station = time.time()
            ev = _insert(r, str(d.get('station') or 'pi')[:20], str(d.get('source') or 'sim')[:10])
            return jsonify({'ok': True, 'status': ev['status']})
        try:
            minutes = max(5, min(24 * 60, int(request.args.get('minutes', 60))))
        except ValueError:
            minutes = 60
        latest, hist = query(minutes)
        live = bool(latest) and time.time() - latest['ts'] < 3 * INTERVAL
        return jsonify({
            'latest': latest, 'eval': evaluate(latest), 'history': hist, 'minutes': minutes, 'live': live,
            'origin': (latest or {}).get('station'),          # pi＝現場監測站；backend＝監測站沒開，後端模擬
            'scenario': _scenario, 'scenarios': [{'key': k, 'name': v[0]} for k, v in SCENARIOS.items()],
            'sensors': [{'key': k, 'name': n, 'unit': u, 'digits': d, 'range': RANGE_TEXT[k], 'limits': LIMITS[k]}
                        for k, n, u, d in SENSORS],
        })

    @app.route('/api/water/scenario', methods=['POST'])
    def api_water_scenario():
        """切換後端模擬的展示情境（只在監測站沒開、由後端模擬時有作用）。"""
        global _scenario
        key = (request.get_json(silent=True) or {}).get('scenario')
        if key not in SCENARIOS:
            return jsonify({'ok': False, 'message': '未知的情境'}), 400
        with _lock:
            _scenario = key
        station_on = time.time() - _last_station <= STATION_TIMEOUT
        return jsonify({'ok': True, 'scenario': key,
                        'message': ('目前資料來自現場監測站，請在監測站網頁「水質」頁切換情境' if station_on
                                    else f'已切換為「{SCENARIOS[key][0]}」，約 30 秒內數值會漸變過去')})
