# ============================================================================
# 檔案 File：monitor.py
# 中文：背景監控迴圈：每 10 秒讀後端、判斷狀態、自動模式亮燈與投餵
# English: Background monitor loop: every 10 s reads the backend, updates status, drives LEDs and feeding in auto mode
# 執行／位置 Usage：Django 啟動時自動執行
# ============================================================================
"""背景監控迴圈：每 10 秒讀一次專題後端。

  1. fishpond.check_once()：讀取專題後端的整批估測結果 → 判斷可信度 → 自動模式下新批次可信就投餵
  2. 自動模式：LED 依可信度狀態執行對應燈號（見 fishpond.STATUS_INFO）
  3. water.tick()：讀一次水質（目前為模擬感測器）→ 存資料庫 → 同步到專題後端；水質異常時優先亮紅燈、暫停投餵

網頁不直接讀硬體，而是讀 fishpond.latest_state() 與資料庫。
"""

import logging
import os
import sys
import threading

from django.db import close_old_connections

logger = logging.getLogger(__name__)

CHECK_INTERVAL = 10          # 背景檢查週期（秒）

_thread = None
_thread_guard = threading.Lock()
_stop = threading.Event()


def log_event(message, level='info'):
    """寫入一筆事件紀錄（失敗不影響監控流程）。"""
    from .models import EventLog
    try:
        EventLog.objects.create(message=message[:200], level=level)
    except Exception:
        logger.exception('寫入事件紀錄失敗')


# 上一次成功亮燈的狀態：狀態改變時蜂鳴器才響，避免每 10 秒響一次。
_last_code = None


def run_fish_led(code):
    """自動模式：依魚池估測可信度執行對應燈號；狀態與上次不同時加上蜂鳴器聲音。"""
    global _last_code
    from . import fishpond, leds
    extra = ('beep',) if code != _last_code else ()
    kw = {'message': '紅燈快閃：水質異常!'} if code == 'water' else {}      # 水質異常與體型異常同為紅燈快閃，訊息分開
    result = leds.run(fishpond.STATUS_INFO[code][2], *extra, source='自動', **kw)
    if isinstance(result, tuple) and result[0]:
        _last_code = code


def check_once():
    """執行一次完整的監控流程（背景迴圈呼叫；單元測試也直接呼叫）。回傳魚池狀態代碼。"""
    from . import fishpond
    from .models import MonitorConfig
    config = MonitorConfig.load()
    code = fishpond.check_once(config)
    if config.mode == MonitorConfig.MODE_AUTO:
        run_fish_led(code)
    return code


def is_running():
    return _thread is not None and _thread.is_alive()


def water_once():
    """讀一次水質（背景迴圈呼叫；先於 check_once，讓燈號與投餵用到最新水質）。"""
    from . import water
    from .models import MonitorConfig
    return water.tick(MonitorConfig.load())


def _loop():
    _stop.wait(2)                # 等 Django 完全啟動
    while not _stop.is_set():
        try:
            water_once()
        except Exception:
            logger.exception('水質讀取發生錯誤')
        try:
            check_once()
        except Exception:
            logger.exception('監控迴圈發生錯誤')
        finally:
            close_old_connections()
        _stop.wait(CHECK_INTERVAL)


def ensure_started():
    """啟動背景監控執行緒（重複呼叫只啟動一次；執行單元測試時不啟動）。"""
    global _thread
    if sys.argv[1:2] == ['test'] or os.environ.get('MONITOR_DISABLED') == '1':
        return
    with _thread_guard:
        if is_running():
            return
        _stop.clear()
        _thread = threading.Thread(target=_loop, name='monitor-loop', daemon=True)
        _thread.start()
        logger.info('背景監控已啟動')
