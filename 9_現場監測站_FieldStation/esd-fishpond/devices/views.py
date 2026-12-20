# ============================================================================
# 檔案 File：views.py
# 中文：網頁與 API：狀態、設定、投餵、LED／RGB 測試、Unity 畫面代理
# English: Page and APIs: status, settings, feeding, LED/RGB tests and Unity frame proxy
# 執行／位置 Usage：Django
# ============================================================================
"""網頁與 API。

頁面：/  魚池監測（平板／手機／筆電瀏覽器）：可信度、最新一批結果、Unity 畫面、水質、投餵、設定、LED 測試、事件
"""

import json
import logging
import re
import time
from datetime import datetime

from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from . import feeder, fishpond, leds, monitor, water
from .models import BatchRecord, EventLog, FeedLog, MonitorConfig

logger = logging.getLogger(__name__)


def _json_body(request):
    """解析 JSON 請求內容；格式錯誤回傳 None。"""
    try:
        return json.loads(request.body or b'{}')
    except json.JSONDecodeError:
        return None


def fishpond_page(request):
    monitor.ensure_started()
    return render(request, 'fishpond.html', {'title': '魚池現場監測站'})


# ============================================================ LED、模式、事件
@require_POST
def control8leds(request, cmd):
    """手動模式的 LED 測試按鈕（5、7~10 可信度燈號，含蜂鳴器聲音；1~4 為作業1閃法）。自動模式時拒絕。"""
    if cmd not in leds.LED_MESSAGES:
        return JsonResponse({'message': '無效的命令!'}, status=400)
    if MonitorConfig.load().mode == MonitorConfig.MODE_AUTO:
        return JsonResponse({'message': '自動模式中，請先切換為手動模式!'})
    extra = ('beep',) if cmd in leds.SOUND_CMDS else ()
    _, message = leds.run(cmd, *extra, source='手動')
    return JsonResponse({'message': message})


@require_POST
def api_mode(request, mode):
    """切換自動 / 手動模式。"""
    if mode not in (MonitorConfig.MODE_AUTO, MonitorConfig.MODE_MANUAL):
        return JsonResponse({'ok': False, 'message': '無效的模式'}, status=400)
    config = MonitorConfig.load()
    if config.mode != mode:
        config.mode = mode
        config.save(update_fields=['mode', 'updated_at'])
        monitor.log_event('切換為' + ('自動模式' if mode == 'auto' else '手動模式'))
    return JsonResponse({'ok': True, 'mode': mode})


@require_GET
def api_hw(request):
    """硬體即時狀態（網頁每 0.5 秒讀一次）：LED 與投餵器是否正在動作、動作已執行多久。不讀資料庫。"""
    return JsonResponse({'led': leds.last_action(), 'feeder': feeder.state(), 'rgb': feeder.rgb_state()})


@require_POST
def api_rgb_test(request):
    """手動模式：測試 RGB 藍燈＋叮咚（不轉馬達）。自動模式時拒絕。"""
    if MonitorConfig.load().mode == MonitorConfig.MODE_AUTO:
        return JsonResponse({'ok': False, 'message': '自動模式中，請先切換為手動模式!'})
    ok, message = feeder.rgb_test()
    if ok:
        monitor.log_event('手動測試：RGB 藍燈＋叮咚')
    return JsonResponse({'ok': ok, 'message': message})


@require_GET
def api_events(request):
    """最近 15 筆事件。"""
    return JsonResponse({'items': [{'time': timezone.localtime(e.created_at).strftime('%m-%d %H:%M:%S'),
                                    'level': e.level, 'message': e.message}
                                   for e in EventLog.objects.all()[:15]]})


# ============================================================ 魚池：可信度、投餵、設定
def _feed_item(f):
    return {'time': timezone.localtime(f.created_at).strftime('%m-%d %H:%M:%S'), 'source': f.source,
            'grams': f.grams, 'turns': f.turns, 'executed': f.executed, 'confirmed': f.confirmed,
            'reason': f.reason, 'note': f.note}


@require_GET
def api_fish_status(request):
    """監測站畫面所需的全部資料。"""
    monitor.ensure_started()
    state = fishpond.latest_state()
    config = MonitorConfig.load()
    latest = state['latest']
    w = water.latest_eval()
    plan = (fishpond.feed_plan(latest, config, w)
            if latest and latest.get('code') == 'trusted' and not (w and w['stop_feed']) else None)
    last_feed = FeedLog.objects.first()
    return JsonResponse({
        'status': state['status'], 'latest': latest, 'running': state['running'],
        'checked_at': state['checked_at'], 'error': state['error'],
        'feed_plan': plan, 'last_feed': _feed_item(last_feed) if last_feed else None,
        'feeder_busy': feeder.is_busy(),
        'config': config.as_dict(),
        'led': leds.last_action(),
        'monitor_running': monitor.is_running(),
        'water': w,
    })


CONFIG_RULES = {   # 欄位: (型別, 最小, 最大, 名稱)
    'min_samples': (int, 5, 500, '可信樣本數下限'), 'len_low': (float, 5, 60, '體長下限'),
    'len_high': (float, 5, 60, '體長上限'), 'feed_rate': (float, 0.1, 10, '投餵率'),
    'grams_per_turn': (float, 0.5, 100, '每轉投餵量'), 'max_turns': (int, 1, 20, '單次最多轉動次數'),
}


def _parse_config(data, config):
    """檢查設定；全部正確時寫入 config，回傳錯誤訊息 list。"""
    errors, values = [], {}
    url = str(data.get('backend_url', config.backend_url)).strip()
    if not (url.startswith('http://') or url.startswith('https://')) or len(url) > 200:
        errors.append('專題後端網址需以 http:// 開頭，例如 http://10.35.135.55:5000')
    for key, (typ, lo, hi, name) in CONFIG_RULES.items():
        try:
            v = typ(data.get(key, getattr(config, key)))
        except (TypeError, ValueError):
            errors.append(f'{name}必須是{"整數" if typ is int else "數字"}')
            continue
        if not lo <= v <= hi:
            errors.append(f'{name}必須介於 {lo} ~ {hi}')
        values[key] = v
    if 'len_low' in values and 'len_high' in values and values['len_high'] - values['len_low'] < 1:
        errors.append('體長上限必須比下限至少大 1 cm')
    if errors:
        return errors
    config.backend_url = url.rstrip('/')
    for k, v in values.items():
        setattr(config, k, v)
    config.auto_feed = bool(data.get('auto_feed', config.auto_feed))
    config.feed_table = bool(data.get('feed_table', config.feed_table))
    return []


def _parse_feeder(data, config):
    """投餵器控制方式與序列埠。"""
    mode = data.get('feeder_mode', config.feeder_mode)
    port = str(data.get('serial_port', config.serial_port)).strip()
    if mode not in ('serial', 'gpio'):
        return ['投餵器控制方式錯誤']
    if not port.startswith('/dev/') or len(port) > 40:
        return ['序列埠需為 /dev/ 開頭，例如 /dev/serial0']
    config.feeder_mode, config.serial_port = mode, port
    return []


@require_POST
def api_fish_config(request):
    """更新監測站設定（JSON）。"""
    data = _json_body(request)
    if data is None:
        return JsonResponse({'ok': False, 'errors': ['資料格式錯誤']}, status=400)
    config = MonitorConfig.load()
    errors = _parse_config(data, config) or _parse_feeder(data, config)
    if errors:
        return JsonResponse({'ok': False, 'errors': errors}, status=400)
    config.save()
    monitor.log_event(f'修改設定：後端 {config.backend_url}、可信樣本 ≥ {config.min_samples}、'
                      f'體長 {config.len_low}~{config.len_high} cm、'
                      f'投餵率{"依體重查表" if config.feed_table else f" {config.feed_rate}%"}、'
                      f'自動投餵{"開" if config.auto_feed else "關"}')
    return JsonResponse({'ok': True, 'config': config.as_dict(), 'message': '設定已儲存'})


@require_POST
def api_fish_feed(request):
    """投餵：{"plan": true} 依最新一批結果（只有可信才投餵）；{"turns": n} 手動轉 n 次。"""
    data = _json_body(request)
    if data is None:
        return JsonResponse({'ok': False, 'message': '資料格式錯誤'}, status=400)
    config = MonitorConfig.load()
    if data.get('plan'):
        latest = fishpond.latest_state()['latest']
        if not latest:
            return JsonResponse({'ok': False, 'message': '尚無完成的批次結果'})
        ok, msg = fishpond.decide_feed(latest, config, source='手動')
        return JsonResponse({'ok': ok, 'message': msg})
    try:
        turns = int(data.get('turns', 1))
    except (TypeError, ValueError):
        return JsonResponse({'ok': False, 'message': '轉動次數必須是整數'}, status=400)
    if not 1 <= turns <= config.max_turns:
        return JsonResponse({'ok': False, 'message': f'轉動次數需介於 1 ~ {config.max_turns}'}, status=400)
    log = FeedLog.objects.create(source='手動', grams=round(turns * config.grams_per_turn, 1), turns=turns,
                                 reason=f'手動投餵 {turns} 次')
    ok, msg = feeder.run(turns, mode=config.feeder_mode, port=config.serial_port, log_id=log.id)
    if ok:
        monitor.log_event(f'手動投餵：轉動 {turns} 次')
    else:
        log.delete()
    return JsonResponse({'ok': ok, 'message': msg})


@require_POST
def api_fish_refresh(request):
    """立即讀取一次專題後端（不用等 10 秒）。"""
    config = MonitorConfig.load()
    code = fishpond.check_once(config)
    if config.mode == MonitorConfig.MODE_AUTO:
        monitor.run_fish_led(code)
    return JsonResponse({'ok': True, 'status': fishpond.latest_state()['status']})


@require_GET
def api_fish_history(request):
    """最近 30 批結果（由舊到新）與最近 10 筆投餵紀錄。"""
    rows = list(BatchRecord.objects.all()[:30])
    rows.reverse()
    return JsonResponse({
        'batches': [{'batch_id': r.batch_id, 'name': r.name, 'n_samples': r.n_samples,
                     'mean_len': r.mean_len, 'mean_wt': r.mean_wt, 'total_kg': r.total_kg,
                     'status': fishpond.STATUS_INFO.get(r.status, (r.status,))[0], 'code': r.status,
                     'time': timezone.localtime(r.finished_at).strftime('%m-%d %H:%M') if r.finished_at else ''}
                    for r in rows],
        'feeds': [_feed_item(f) for f in FeedLog.objects.all()[:10]],
    })


# ============================================================ Unity 虛擬魚池畫面（由本站代理）
_FRAME_RE = re.compile(r'^frame_\d{1,3}\.jpg$')
FRAME_LIVE_S = 10          # 最新一幀超過 10 秒就不算即時（Unity 每秒送一幀）


@require_GET
def api_fish_frame(request):
    """專題後端 /api/sim-latest 的最新一幀資訊與 YOLOv8 偵測框。"""
    try:
        meta = fishpond.fetch_path(MonitorConfig.load().backend_url, '/api/sim-latest', timeout=3)
    except Exception:
        return JsonResponse({'status': 'offline'})
    if meta.get('status') == 'no_data' or not meta.get('url'):
        return JsonResponse({'status': 'no_data'})
    fname = meta['url'].split('/sim-img/')[-1].split('?')[0]
    ts = meta.get('timestamp')
    return JsonResponse({
        'status': 'ok', 'id': meta.get('id'), 'source': meta.get('source'),
        'img': f"/api/fish/frame.jpg?f={fname}&v={meta.get('id')}",
        'img_w': meta.get('img_w'), 'img_h': meta.get('img_h'),
        'age_s': round(time.time() - float(ts), 1) if ts else None,
        'time': timezone.localtime(timezone.make_aware(datetime.fromtimestamp(float(ts)))).strftime('%m-%d %H:%M:%S') if ts else '',
        'live': bool(ts) and time.time() - float(ts) <= FRAME_LIVE_S and meta.get('source') == 'unity',
        'detections': [{'bbox': d.get('bbox'), 'species': d.get('species'), 'conf': d.get('conf'),
                        'length_cm': d.get('length_cm'), 'weight_g': d.get('weight_g'),
                        'range': d.get('range'), 'ok': d.get('ok'), 'len_c': d.get('len_c'), 'wt_c': d.get('wt_c')}
                       for d in meta.get('detections', [])],
    })


@require_GET
def api_fish_frame_img(request):
    """代理最新一幀 JPEG（只允許 frame_數字.jpg）。"""
    fname = request.GET.get('f', '')
    if not _FRAME_RE.match(fname):
        return HttpResponse(status=404)
    try:
        body = fishpond.fetch_path(MonitorConfig.load().backend_url, '/sim-img/' + fname, raw=True, timeout=3)
    except Exception:
        return HttpResponse(status=502)
    resp = HttpResponse(body, content_type='image/jpeg')
    resp['Cache-Control'] = 'no-store'
    return resp


# ============================================================ 水質（目前為模擬感測器）
@require_GET
def api_water(request):
    """最新水質、判斷結果與最近 N 分鐘趨勢：?minutes=60"""
    monitor.ensure_started()
    try:
        minutes = max(5, min(24 * 60, int(request.GET.get('minutes', 60))))
    except ValueError:
        minutes = 60
    latest = water.latest()
    return JsonResponse({
        'latest': latest, 'eval': water.evaluate(latest) if latest else None,
        'history': water.history(minutes), 'minutes': minutes,
        'scenario': water.scenario(), 'scenarios': [{'key': k, 'name': v[0]} for k, v in water.SCENARIOS.items()],
        'sensors': [{'key': k, 'name': n, 'unit': u, 'digits': d, 'range': water.RANGE_TEXT[k], 'limits': water.LIMITS[k]}
                    for k, n, u, d in water.SENSORS],
        'source': latest['source'] if latest else 'sim',
    })


@require_POST
def api_water_scenario(request):
    """切換模擬感測器的展示情境：{"scenario": "normal" | "low_do" | "ph_high" | "cold" | "turbid"}"""
    data = _json_body(request) or {}
    key = data.get('scenario')
    if key not in water.SCENARIOS:
        return JsonResponse({'ok': False, 'message': '未知的情境'}, status=400)
    water.set_scenario(key)
    monitor.log_event(f'模擬水質情境：{water.SCENARIOS[key][0]}')
    return JsonResponse({'ok': True, 'scenario': key, 'message': f'已切換為「{water.SCENARIOS[key][0]}」，約 30 秒內數值會漸變過去'})
