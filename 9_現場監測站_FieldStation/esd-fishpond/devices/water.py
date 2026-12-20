# ============================================================================
# 檔案 File：water.py
# 中文：水質感測（目前為模擬感測器）：溶氧 DO、pH、水溫、濁度、TDS；判斷水質安全並回傳對投餵的影響
# English: Water-quality sensing (simulated for now): DO, pH, temperature, turbidity, TDS; judges safety and its effect on feeding
# 執行／位置 Usage：由 monitor.py 每 10 秒呼叫 tick()
# ============================================================================
"""【水質監測】每 10 秒讀一次水質（目前用模擬感測器），存入監測站資料庫，並同步到專題後端。

感測項目（之後接上實體感測器時，由 Arduino UNO 類比腳位讀取，經序列埠送 `WQ,do=..,ph=..,t=..,ntu=..,tds=..`）：
  溶氧 DO（mg/L）、pH、水溫（°C）、濁度（NTU）、總溶解固體 TDS（ppm）

判斷規則（吳郭魚常見養殖建議；數值集中在 LIMITS，可依現場調整）：
  溶氧  < 3 mg/L 危險（停餵、開增氧機）；3～5 mg/L 注意
  pH    < 6.0 或 > 9.0 危險（停餵）；6.0～6.5、8.5～9.0 注意
  水溫  < 16 或 > 36 °C 危險（停餵）；16～22、32～36 °C 注意（投餵量減半，魚食慾下降）
  濁度  > 50 NTU 注意（建議換水）
  TDS   > 1000 ppm 注意（建議換水）

整體水質：任一項危險 → danger（監測站紅燈、暫停投餵）；任一項注意 → warn；否則 ok。

模擬感測器：依時間做日夜變化（白天藻類光合作用 → 溶氧、pH 上升；清晨最低），再加上小幅雜訊。
展示時可切換情境（溶氧不足、pH 過高、水溫偏低、水質混濁），數值約 30 秒內漸變到該情境。
"""

import json
import logging
import math
import random
import threading
import time
from urllib.request import Request, urlopen

from django.utils import timezone

logger = logging.getLogger(__name__)

# 感測項目：鍵, 名稱, 單位, 小數位
SENSORS = [
    ('do_mgl', '溶氧', 'mg/L', 1),
    ('ph', 'pH', '', 2),
    ('temp_c', '水溫', '°C', 1),
    ('turbidity_ntu', '濁度', 'NTU', 0),
    ('tds_ppm', 'TDS', 'ppm', 0),
]
SENSOR_NAME = {k: n for k, n, _, _ in SENSORS}

# 安全範圍：鍵 → (危險下限, 注意下限, 注意上限, 危險上限)；None 表示不檢查
LIMITS = {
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
TEMP_WARN_FACTOR = 0.5          # 水溫「注意」時投餵量乘上的比例

# 展示情境：鍵 → (名稱, {感測項目: 目標值})
SCENARIOS = {
    'normal': ('正常', {}),
    'low_do': ('溶氧不足', {'do_mgl': 2.2}),
    'ph_high': ('pH 過高', {'ph': 9.3}),
    'cold': ('水溫偏低', {'temp_c': 19.0}),
    'turbid': ('水質混濁', {'turbidity_ntu': 85.0}),
}

PUSH_TIMEOUT = 3              # 同步到專題後端的逾時秒數
KEEP_DAYS = 7                 # 監測站資料庫保留天數

_lock = threading.Lock()
_scenario = 'normal'
_sim = {}                     # 模擬器目前的數值
_tick_no = 0


# ---------------------------------------------------------------- 模擬感測器
def _baseline(now=None):
    """依時間計算「正常情況」的水質（日夜變化）。下午約 15 時溶氧、pH、水溫最高，清晨約 3 時最低。"""
    t = time.localtime(now or time.time())
    h = t.tm_hour + t.tm_min / 60
    s = math.sin(2 * math.pi * (h - 9) / 24)
    return {'do_mgl': 6.4 + 1.5 * s, 'ph': 7.6 + 0.35 * s, 'temp_c': 28.0 + 1.3 * s,
            'turbidity_ntu': 18.0, 'tds_ppm': 420.0}


NOISE = {'do_mgl': 0.08, 'ph': 0.02, 'temp_c': 0.05, 'turbidity_ntu': 0.8, 'tds_ppm': 3.0}


def simulate(now=None, rng=random):
    """產生一筆模擬讀值：數值往（日夜基準 + 情境目標）漸變，再加雜訊。"""
    with _lock:
        target = _baseline(now)
        target.update(SCENARIOS[_scenario][1])
        if not _sim:
            _sim.update(target)
        for k, _, _, d in SENSORS:
            _sim[k] += 0.35 * (target[k] - _sim[k]) + rng.gauss(0, NOISE[k])
        out = {k: round(_sim[k], d if d else 0) for k, _, _, d in SENSORS}
    out['turbidity_ntu'] = max(0.0, out['turbidity_ntu'])
    out['do_mgl'] = max(0.0, out['do_mgl'])
    return out


def set_scenario(key):
    global _scenario
    if key not in SCENARIOS:
        raise ValueError('未知的情境')
    with _lock:
        _scenario = key


def scenario():
    return _scenario


def parse_wq_line(line):
    """解析 Arduino 送來的水質行 `WQ,do=6.2,ph=7.4,t=27.5,ntu=18,tds=420`（接上實體感測器時使用）。"""
    alias = {'do': 'do_mgl', 'ph': 'ph', 't': 'temp_c', 'ntu': 'turbidity_ntu', 'tds': 'tds_ppm'}
    if not line.startswith('WQ,'):
        return None
    out = {}
    for part in line.strip()[3:].split(','):
        k, _, v = part.partition('=')
        if k in alias:
            try:
                out[alias[k]] = float(v)
            except ValueError:
                pass
    return out or None


# ---------------------------------------------------------------- 判斷
def _level(key, v):
    if v is None or key not in LIMITS:
        return 'ok'
    dlo, wlo, whi, dhi = LIMITS[key]
    if (dlo is not None and v < dlo) or (dhi is not None and v > dhi):
        return 'danger'
    if (wlo is not None and v < wlo) or (whi is not None and v > whi):
        return 'warn'
    return 'ok'


def evaluate(r):
    """判斷一筆讀值。回傳 {status, items[], feed_factor, stop_feed, advice}。"""
    if not r:
        return None
    items, worst = [], 'ok'
    rank = {'ok': 0, 'warn': 1, 'danger': 2}
    factor, advice = 1.0, []
    for k, name, unit, d in SENSORS:
        v = r.get(k)
        lv = _level(k, v)
        msg = ''
        if lv != 'ok':
            msg = ADVICE[k][0 if lv == 'danger' else 1] or ADVICE[k][1]
            advice.append(msg)
        if k == 'temp_c' and lv == 'warn':
            factor = min(factor, TEMP_WARN_FACTOR)
        if rank[lv] > rank[worst]:
            worst = lv
        items.append({'key': k, 'name': name, 'unit': unit, 'value': v, 'level': lv,
                      'range': RANGE_TEXT[k], 'msg': msg})
    stop = worst == 'danger'
    return {'status': worst, 'label': {'ok': '水質正常', 'warn': '水質注意', 'danger': '水質異常'}[worst],
            'items': items, 'feed_factor': 0.0 if stop else factor, 'stop_feed': stop,
            'advice': '；'.join(advice) if advice else '各項水質都在安全範圍內'}


# ---------------------------------------------------------------- 讀取、儲存、同步
def latest():
    """最新一筆讀值（dict），沒有資料時回傳 None。"""
    from .models import WaterReading
    w = WaterReading.objects.first()
    return w.as_dict() if w else None


def latest_eval(max_age=120):
    """最新一筆讀值的判斷結果；超過 max_age 秒沒有新資料時回傳 None（不影響投餵）。"""
    from .models import WaterReading
    w = WaterReading.objects.first()
    if not w or (timezone.now() - w.created_at).total_seconds() > max_age:
        return None
    return evaluate(w.as_dict())


def push(backend_url, reading, ev):
    """把讀值同步到專題後端（POST /api/water）；失敗不影響監測站。"""
    body = dict(reading, status=ev['status'], station='pi')
    req = Request(backend_url.rstrip('/') + '/api/water', data=json.dumps(body).encode('utf-8'),
                  headers={'Content-Type': 'application/json'}, method='POST')
    with urlopen(req, timeout=PUSH_TIMEOUT) as r:
        r.read()


def tick(config):
    """讀一次水質 → 存入資料庫 → 狀態改變寫事件 → 同步到後端。回傳判斷結果。"""
    global _tick_no
    from .models import WaterReading
    from .monitor import log_event
    prev = WaterReading.objects.first()
    prev_status = prev.status if prev else None
    r = simulate()
    ev = evaluate(r)
    WaterReading.objects.create(source='sim', status=ev['status'], **r)
    if ev['status'] != prev_status and prev_status is not None:
        log_event(f"水質：{ev['label']}（{ev['advice']}）"[:200], {'ok': 'info', 'warn': 'warning'}.get(ev['status'], 'danger'))
    _tick_no += 1
    if _tick_no % 60 == 0:
        WaterReading.objects.filter(created_at__lt=timezone.now() - timezone.timedelta(days=KEEP_DAYS)).delete()
    try:
        push(config.backend_url, dict(r, source='sim'), ev)
    except Exception as e:          # 後端沒開或網路慢：只記錄，不中斷
        logger.debug('水質同步到後端失敗：%s', e)
    return ev


def history(minutes=60, max_points=240):
    """最近 minutes 分鐘的讀值（時間由舊到新），點數過多時平均抽樣。"""
    from .models import WaterReading
    since = timezone.now() - timezone.timedelta(minutes=minutes)
    rows = list(WaterReading.objects.filter(created_at__gte=since).order_by('created_at'))
    if len(rows) > max_points:
        step = len(rows) / max_points
        rows = [rows[int(i * step)] for i in range(max_points - 1)] + [rows[-1]]   # 一定保留最新一筆
    return [w.as_dict() for w in rows]


def reset():
    """測試用：清除模擬器狀態。"""
    global _scenario, _tick_no
    with _lock:
        _scenario, _tick_no = 'normal', 0
        _sim.clear()
