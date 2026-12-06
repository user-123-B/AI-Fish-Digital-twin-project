# ============================================================================
# 檔案 File：feeder.py
# 中文：投餵器背景執行：同一時間只轉一次，結果（Arduino 回報）寫回投餵紀錄；RGB 測試
# English: Runs the feeder in the background (one at a time) and writes the Arduino confirmation back to the feed log; RGB test
# 執行／位置 Usage：由 views／fishpond 呼叫
# ============================================================================
"""投餵器：在背景執行緒以子程序執行 control-feeder.py，同一時間只有一個投餵動作。

  serial 模式：樹莓派送 "FEED n" 給 Arduino，Arduino 轉完回報 "DONE n" → 投餵紀錄標為「已確認」
  gpio 模式  ：樹莓派直接從 GPIO18 送 PWM（備援，沒有回報確認）

投餵結果寫回 FeedLog.confirmed：None = 等待回報、True = 已確認、False = 失敗（並寫事件）。
"""

import json
import logging
import subprocess
import sys
import threading
import time

from django.conf import settings
from django.db import close_old_connections

logger = logging.getLogger(__name__)

FEEDER_SCRIPT = settings.BASE_DIR / 'control-feeder.py'
_lock = threading.Lock()
# 最近一次投餵動作（網頁的投餵器動畫用：只有馬達真的在轉時才動）
_state = {'turns': 0, 'mode': '', 'seq': 0, 'started': None}
_state_guard = threading.Lock()
# 目前佔用投餵器（RGB 腳位）的是哪種動作：'feed' 投餵、'rgb' RGB 測試（兩者共用同一把鎖，不會同時執行）
_kind = {'v': ''}
# 最近一次 RGB 測試（網頁的 RGB 圖示用）
_rgb = {'seq': 0, 'started': None}


def is_busy():
    """投餵器是否正在轉動。"""
    return _lock.locked()


def state():
    """投餵器目前狀態：busy、本次轉動次數、已執行毫秒數（給 /api/hw）。"""
    with _state_guard:
        d = dict(_state)
    started = d.pop('started')
    d['elapsed_ms'] = int((time.monotonic() - started) * 1000) if started is not None else None
    d['busy'] = is_busy() and _kind['v'] == 'feed'
    return d


def rgb_state():
    """RGB 測試目前狀態（給 /api/hw）。"""
    with _state_guard:
        d = dict(_rgb)
    started = d.pop('started')
    d['elapsed_ms'] = int((time.monotonic() - started) * 1000) if started is not None else None
    d['busy'] = is_busy() and _kind['v'] == 'rgb'
    return d


def _rgb_worker():
    try:
        result = subprocess.run([sys.executable or 'python3', str(FEEDER_SCRIPT), '--rgb-test'],
                                cwd=settings.BASE_DIR, capture_output=True, text=True, timeout=15)
        ok, message = _parse(result.stdout)
        (logger.info if ok else logger.error)(message)
    except Exception as e:
        logger.error('RGB 測試失敗：%s', e)
    finally:
        _lock.release()


def rgb_test():
    """手動測試 RGB 藍燈＋叮咚（不轉馬達）。投餵中時拒絕。回傳 (是否已開始, 訊息)。"""
    if not _lock.acquire(blocking=False):
        return False, '投餵器正在轉動中，請稍候'
    with _state_guard:
        _kind['v'] = 'rgb'
        _rgb.update(seq=_rgb['seq'] + 1, started=time.monotonic())
    threading.Thread(target=_rgb_worker, daemon=True).start()
    return True, 'RGB 藍燈＋叮咚測試中（馬達不轉）'


def _parse(stdout):
    """取 control-feeder.py 最後一行 JSON。"""
    for line in reversed(stdout.strip().splitlines()):
        try:
            d = json.loads(line)
            return bool(d.get('ok')), d.get('message', '')
        except (ValueError, AttributeError):
            continue
    return False, '投餵器沒有輸出結果'


def _worker(turns, mode, port, log_id):
    ok, message = False, ''
    try:
        result = subprocess.run(
            [sys.executable or 'python3', str(FEEDER_SCRIPT), str(turns), '--mode', mode, '--port', port],
            cwd=settings.BASE_DIR, capture_output=True, text=True, timeout=turns * 2 + 15)
        ok, message = _parse(result.stdout)
        if result.returncode != 0 and not message:
            message = (result.stderr.strip().splitlines() or ['投餵器執行失敗'])[-1]
    except subprocess.TimeoutExpired:
        message = '投餵器逾時沒有回應'
    except Exception as e:
        message = f'投餵器執行失敗：{e}'
    finally:
        _lock.release()
    try:
        from .models import FeedLog
        from .monitor import log_event
        if log_id is not None:
            FeedLog.objects.filter(id=log_id).update(confirmed=ok, note=message[:200])
        (logger.info if ok else logger.error)(message)
        if not ok:
            log_event(f'投餵未完成：{message}', 'warning')
    finally:
        close_old_connections()


def run(turns, mode='serial', port='/dev/serial0', log_id=None):
    """讓伺服馬達轉動 turns 次。回傳 (是否已開始, 訊息)；完成與否稍後寫回 FeedLog(log_id)。"""
    turns = int(turns)
    if not 1 <= turns <= 20:
        return False, '轉動次數需介於 1~20'
    if not _lock.acquire(blocking=False):
        return False, '投餵器正在轉動中，請稍候'
    with _state_guard:
        _kind['v'] = 'feed'
        _state.update(turns=turns, mode=mode, seq=_state['seq'] + 1, started=time.monotonic())
    # 投餵中的 RGB 藍燈與「叮咚」由 control-feeder.py 直接控制：馬達轉多久藍燈就亮多久（手動、自動都一樣）
    threading.Thread(target=_worker, args=(turns, mode, port, log_id), daemon=True).start()
    return True, f'投餵器轉動 {turns} 次（{"Arduino" if mode == "serial" else "GPIO18"}）'
