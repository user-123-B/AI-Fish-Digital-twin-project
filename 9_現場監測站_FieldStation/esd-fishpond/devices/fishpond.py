# ============================================================================
# 檔案 File：fishpond.py
# 中文：魚池判斷核心：讀取專題後端批次結果、判斷可信度（樣本數、體長範圍）、依 FAO 表計算投餵量、新批次可信才自動投餵
# English: Pond logic: reads batch results from the backend, judges reliability (sample count, length range), computes feed amount from the FAO table, auto-feeds only trusted new batches
# 執行／位置 Usage：由 monitor.py 每 10 秒呼叫
# ============================================================================
"""【魚池監測站】讀取專題後端的整批體型估測結果，判斷估測可信度，並決定燈號與是否投餵。

與專題的關係：
  專題「基於AI影像辨識之虛擬魚隻體型估測與智慧監測系統」的後端（03_flask_backend.py）
  每完成一批量測，就能由 GET /api/batch/results 取得整批平均體長、平均體重、合格樣本數與分布。
  本模組在樹莓派上每 10 秒讀取一次（由 monitor.py 的背景執行緒呼叫 check_once），
  把「數字」轉成現場看得懂的「可信度燈號」，並且只在估測可信時才自動投餵。

可信度判斷（依優先順序）：
  measuring    正在量測（收樣本）  → 黃燈流水（命令 9）
  waiting      尚無完成的批次或暫時讀不到後端 → 黃燈呼吸（命令 8）
  abnormal     平均體長超出正常範圍 → 紅燈快閃（命令 7），不投餵
  insufficient 合格樣本數 < 門檻    → 黃燈雙閃（命令 10），不投餵（專題報告：30 個以上整批誤差才穩定）
  trusted      樣本足夠且體型正常   → 綠燈恆亮（命令 5），可自動投餵
  water        水質異常（優先於以上全部）→ 紅燈快閃（命令 7），不投餵；水溫偏離適溫時投餵量減半（water.py）

投餵量 = 估計總重 × 投餵率；伺服馬達轉動次數 = 投餵量 ÷ 每轉投餵量（四捨五入，至少 1、至多 max_turns）。
  估計總重 = 估測平均體重 × 放養尾數（養殖場放養時已知尾數；本系統由後端提供）
  投餵率：預設依「估測平均體重」查 FAO 吳郭魚投餵表（魚越大、每日投餵率越低），也可改用固定投餵率。
"""

import json
import logging
import threading
from datetime import datetime
from urllib.error import URLError
from urllib.request import urlopen

from django.utils import timezone

logger = logging.getLogger(__name__)

# 狀態代碼 → (顯示名稱, Bootstrap 顏色, LED 命令, 說明)
STATUS_INFO = {
    'measuring': ('量測中', 'info', '9', '正在收集樣本，量測完成後會自動判斷'),
    'waiting': ('等待量測資料', 'secondary', '8', '尚無完成的批次，請在 Unity 開始批次量測（並確認專題後端已啟動）'),
    'abnormal': ('體型異常', 'danger', '7', '平均體長超出正常範圍，請檢查魚群、鏡頭或校正設定；暫停投餵'),
    'insufficient': ('樣本不足', 'warning', '10', '合格樣本不足，估測結果尚不可信，請延長拍攝時間；暫停投餵'),
    'trusted': ('估測可信', 'success', '5', '樣本足夠且體型正常，可依估測結果投餵'),
    # 水質優先：溶氧、pH 或水溫超出安全範圍時，不論估測結果都亮紅燈並暫停投餵（見 water.py）
    'water': ('水質異常', 'danger', '7', '溶氧、pH 或水溫超出安全範圍，暫停投餵；請先處理水質（開增氧機、換水）'),
}

FETCH_TIMEOUT = 5          # 讀取後端的逾時秒數

_state_lock = threading.Lock()
_state = {'code': None, 'latest': None, 'running': None, 'checked_at': None, 'error': None, 'water': None}
_primed = False            # 啟動後第一次成功讀取：把既有批次記為已處理，不補投餵
_last_code = None


# ---------------------------------------------------------------- 讀取後端
def fetch(base_url):
    """讀取專題後端最新一次實驗的整批結果（本方法 yolo_corr）。失敗時拋出例外。"""
    url = base_url.rstrip('/') + '/api/batch/results?run=latest&method=yolo_corr'
    with urlopen(url, timeout=FETCH_TIMEOUT) as r:
        return json.loads(r.read().decode('utf-8'))


def fetch_path(base_url, path, raw=False, timeout=FETCH_TIMEOUT):
    """讀取專題後端任一路徑（例如 Unity 最新畫面）；raw=True 回傳 bytes（影像），否則回傳 JSON。"""
    with urlopen(base_url.rstrip('/') + path, timeout=timeout) as r:
        body = r.read()
    return body if raw else json.loads(body.decode('utf-8'))


def _ts(t):
    """後端時間戳記（秒）→ 帶時區的 datetime。"""
    if not t:
        return None
    return timezone.make_aware(datetime.fromtimestamp(float(t)))


def summarize(b):
    """把後端的一批結果整理成監測站需要的欄位。"""
    if not b:
        return None
    est = b.get('est') or {}
    det = b.get('detect') or {}
    total_kg = est.get('total_kg')
    if total_kg is None and est.get('mean_wt') and b.get('n_fish'):
        total_kg = round(est['mean_wt'] * b['n_fish'] / 1000, 2)
    true = b.get('true') or {}
    return {
        'id': b.get('id'), 'run_id': b.get('run_id') or '', 'name': b.get('name') or '', 'rep': b.get('rep'),
        'status': b.get('status'), 'n_fish': b.get('n_fish'),
        'n_samples': int(b.get('n_samples') or 0), 'n_samples_raw': int(b.get('n_samples_raw') or 0),
        'mean_len': est.get('mean_len'), 'mean_wt': est.get('mean_wt'), 'total_kg': total_kg,
        'hist': est.get('hist'), 'true_hist': true.get('hist'), 'hist_bins': b.get('hist_bins'),
        'recall_pct': det.get('recall_pct'), 'precision_pct': det.get('precision_pct'),
        'ended': timezone.localtime(_ts(b['ended'])).strftime('%m-%d %H:%M:%S') if b.get('ended') else None,
    }


def judge(s, config):
    """判斷一批「已完成」結果的可信度：abnormal / insufficient / trusted。"""
    if s['mean_len'] is not None and not (config.len_low <= s['mean_len'] <= config.len_high):
        return 'abnormal'
    if s['mean_len'] is None or s['n_samples'] < config.min_samples:
        return 'insufficient'
    return 'trusted'


def evaluate(data, config):
    """由後端回傳的資料判斷目前狀態。回傳 (狀態代碼, 最新已完成批次摘要, 進行中批次摘要)。"""
    batches = data.get('batches') or []
    done = [b for b in batches if b.get('status') == 'done']
    latest = summarize(done[-1]) if done else None
    if latest:
        latest['code'] = judge(latest, config)
    running = summarize(data.get('running'))
    if running:
        return 'measuring', latest, running
    if not latest:
        return 'waiting', None, None
    return latest['code'], latest, None


# ---------------------------------------------------------------- 投餵
# FAO 吳郭魚精養投餵表（配合飼料，網箱／水槽／池塘）：魚體重(g) → 每日投餵率(% 體重)
#   1–5 g：10–6%　5–20 g：6–4%　20–100 g：4–3%　100–250 g：3–2%　>250 g：2–1.5%
#   來源：FAO, Table 28. Feeding table for tilapia using formulated feed under intensive farming system
#         https://www.fao.org/fileadmin/user_upload/affris/docs/tilapiaT28.pdf
# 每個體重區間取範圍中間值
FEED_TABLE = [(5, 8.0, '1–5 g'), (20, 5.0, '5–20 g'), (100, 3.5, '20–100 g'),
              (250, 2.5, '100–250 g'), (float('inf'), 1.75, '>250 g')]


def table_rate(mean_wt):
    """依平均體重查 FAO 投餵表，回傳 (投餵率 %, 體重區間)。"""
    for upper, rate, label in FEED_TABLE:
        if mean_wt <= upper:
            return rate, label
    return FEED_TABLE[-1][1], FEED_TABLE[-1][2]


def feed_plan(s, config, water=None):
    """依一批可信的結果計算投餵量。回傳 {grams 應投, turns 轉動次數, dispensed 本次實際投, capped 是否超過單次上限,
    rate 投餵率, basis 依據}；無法計算時回傳 None。超過單次上限時只投上限的量，其餘由下次（或分次）投餵。"""
    if not s or not s.get('total_kg'):
        return None
    if config.feed_table and s.get('mean_wt'):
        rate, band = table_rate(s['mean_wt'])
        basis = f'FAO 投餵表（平均體重 {s["mean_wt"]} g，{band}）'
    else:
        rate, basis = config.feed_rate, '固定投餵率'
    grams = s['total_kg'] * 1000 * rate / 100
    if water and 0 < water.get('feed_factor', 1) < 1:          # 水溫偏離適溫：魚食慾下降，投餵量打折
        grams *= water['feed_factor']
        basis += f'；水溫偏離適溫 × {water["feed_factor"]}'
    grams = round(grams, 1)
    need = int(round(grams / config.grams_per_turn)) if config.grams_per_turn > 0 else 0
    turns = max(1, min(config.max_turns, need))
    return {'grams': grams, 'turns': turns, 'dispensed': round(turns * config.grams_per_turn, 1),
            'capped': need > config.max_turns, 'rate': rate, 'basis': basis}


def decide_feed(s, config, source='自動'):
    """依一批結果決定是否投餵並記錄；只有 trusted 才投餵。回傳 (是否投餵, 訊息)。"""
    from . import feeder
    from .models import FeedLog
    from .monitor import log_event
    from . import water as wq
    code = s.get('code') or judge(s, config)
    w = wq.latest_eval()
    if code == 'trusted' and w and w['stop_feed']:
        code = 'water'
    if code != 'trusted':
        reason = f"{s['name']}：{STATUS_INFO[code][0]}，暫停投餵"
        FeedLog.objects.create(batch_id=s['id'], source=source, executed=False, reason=reason)
        log_event(reason, 'warning')
        return False, reason
    plan = feed_plan(s, config, w)
    if not plan:
        reason = f"{s['name']}：無估計總重，無法計算投餵量"
        FeedLog.objects.create(batch_id=s['id'], source=source, executed=False, reason=reason)
        return False, reason
    grams, turns = plan['grams'], plan['turns']
    reason = (f"{s['name']}：估計總重 {s['total_kg']} kg × 投餵率 {plan['rate']}%（{plan['basis']}）= {grams} g，"
              f"轉動 {turns} 次投 {plan['dispensed']} g" + ("（已達單次上限，其餘分次）" if plan['capped'] else ""))
    log = FeedLog.objects.create(batch_id=s['id'], source=source, grams=plan['dispensed'], turns=turns, reason=reason)
    started, msg = feeder.run(turns, mode=config.feeder_mode, port=config.serial_port, log_id=log.id)
    if not started:
        reason += f"（未執行：{msg}）"
        FeedLog.objects.filter(id=log.id).update(executed=False, grams=0, turns=0, reason=reason[:200])
    log_event(('投餵：' if started else '投餵失敗：') + reason, 'info' if started else 'warning')
    return started, reason


# ---------------------------------------------------------------- 背景監控（每 10 秒）
def _save_batches(data, config):
    """把已完成的批次存入 BatchRecord；回傳「這次新出現」的批次摘要 list。"""
    from .models import BatchRecord
    new = []
    for b in data.get('batches') or []:
        if b.get('status') != 'done':
            continue
        s = summarize(b)
        s['code'] = judge(s, config)
        _, created = BatchRecord.objects.update_or_create(batch_id=s['id'], defaults={
            'run_id': s['run_id'], 'name': s['name'], 'finished_at': _ts(b.get('ended')),
            'n_samples': s['n_samples'], 'mean_len': s['mean_len'], 'mean_wt': s['mean_wt'],
            'total_kg': s['total_kg'], 'status': s['code']})
        if created:
            new.append(s)
    return new


def check_once(config):
    """讀取後端一次：更新狀態、記錄新批次、狀態改變寫事件；自動模式下對新完成的批次決定投餵。
    回傳狀態代碼（monitor.py 依此決定 LED 燈號）。"""
    global _primed, _last_code
    from .monitor import log_event
    error = None
    try:
        data = fetch(config.backend_url)
        code, latest, running = evaluate(data, config)
        new = _save_batches(data, config)
        if not _primed:
            _primed = True                       # 啟動前就完成的批次只記錄，不補投餵
        else:
            for s in new:
                log_event(f"新批次完成：{s['name']}，平均體長 {s['mean_len']} cm、合格樣本 {s['n_samples']} 個"
                          f"（{STATUS_INFO[s['code']][0]}）",
                          'info' if s['code'] == 'trusted' else 'warning')
                if config.auto_feed and config.mode == config.MODE_AUTO:
                    decide_feed(s, config, source='自動')
    except (URLError, OSError, ValueError) as e:
        # 讀不到後端時視為「等待量測資料」（不另設連線異常燈號），錯誤原因保留在狀態中供網頁顯示
        code, latest, running, error = 'waiting', None, None, str(e) or e.__class__.__name__
    from . import water as wq
    w = wq.latest_eval()
    if w and w['stop_feed']:
        code = 'water'                           # 水質異常優先：紅燈、暫停投餵
    with _state_lock:
        _state.update(code=code, latest=latest, running=running, checked_at=timezone.now(), error=error, water=w)
    if code != _last_code:
        level = {'trusted': 'info', 'measuring': 'info', 'waiting': 'info', 'insufficient': 'warning'}.get(code, 'danger')
        log_event(f"魚池狀態：{STATUS_INFO[code][0]}", level)
        _last_code = code
    return code


def latest_state():
    """回傳最新狀態（給 /api/fish/status）。"""
    with _state_lock:
        data = dict(_state)
    code = data['code']
    data['status'] = ({'code': code, 'label': STATUS_INFO[code][0], 'level': STATUS_INFO[code][1],
                       'advice': STATUS_INFO[code][3]} if code else
                      {'code': None, 'label': '等待第一次讀取', 'level': 'secondary', 'advice': '系統啟動中，請稍候'})
    if data['checked_at'] is not None:
        data['checked_at'] = timezone.localtime(data['checked_at']).strftime('%Y-%m-%d %H:%M:%S')
    return data


def reset():
    """測試用：清除模組內的記憶狀態。"""
    global _primed, _last_code
    _primed, _last_code = False, None
    with _state_lock:
        _state.update(code=None, latest=None, running=None, checked_at=None, error=None, water=None)
