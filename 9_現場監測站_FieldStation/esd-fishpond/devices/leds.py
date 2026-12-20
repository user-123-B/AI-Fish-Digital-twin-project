# ============================================================================
# 檔案 File：leds.py
# 中文：LED 命令排程：手動測試與自動模式共用，同一時間只執行一個燈號
# English: LED command runner shared by manual tests and auto mode (one pattern at a time)
# 執行／位置 Usage：由 views／monitor 呼叫
# ============================================================================
"""LED 控制共用模組：網頁按鈕（手動）與背景監控（自動）共用同一把鎖，同一時間只有一個 LED 動作。

LED 命令（對應 control-leds.py）：
  1 = 閃爍奇數燈  2 = 閃爍偶數燈  3 = PWM 漸亮漸暗  4 = 跑馬燈（作業1閃法，手動模式）
  魚池估測可信度燈號（綠=第1、4、7顆，黃=第2、5、8顆，紅=第3、6顆）：
    5 = 綠燈漸亮恆亮（估測可信）  7 = 紅燈快閃（體型異常）
    8 = 黃燈呼吸（等待量測資料）  9 = 黃燈流水（量測中）        10 = 黃燈雙閃（樣本不足）
  額外參數 'beep' 時蜂鳴器發出該狀態的聲音（每種燈號一種聲音）。
  RGB LED 只在投餵時亮藍燈，由 control-feeder.py 控制，不經過這裡。
"""

import json
import logging
import subprocess
import sys
import threading
import time

from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)

LEDS_SCRIPT = settings.BASE_DIR / 'control-leds.py'

# 各命令在網頁「LED 狀態」顯示的訊息。
LED_MESSAGES = {
    '1': '奇數LED燈正在閃爍!',
    '2': '偶數LED燈正在閃爍!',
    '3': '正用PWM驅動LED燈!',
    '4': 'LED正在執行跑馬燈!',
    '5': '綠燈恆亮：估測可信!',
    '7': '紅燈快閃：體型異常!',
    '8': '黃燈呼吸：等待量測資料!',
    '9': '黃燈流水：量測中!',
    '10': '黃燈雙閃：樣本不足!',
}

# 有對應蜂鳴器聲音的命令（可信度狀態燈號）
SOUND_CMDS = {'5', '7', '8', '9', '10'}

# 同一時間只允許一個 LED 動作（手動按鈕與自動模式共用）。
_lock = threading.Lock()

# 最近一次 LED 動作，提供網頁顯示「目前/上次燈號」。
_last = {'cmd': None, 'message': '尚未執行', 'source': '', 'time': None, 'seq': 0, 'started': None, 'beep': False}
_last_guard = threading.Lock()


def is_busy():
    """LED 動作是否仍在執行中。"""
    return _lock.locked()


def last_action():
    """回傳最近一次 LED 動作的資訊（給 /api/fish/status、/api/hw 使用）。

    seq 每執行一次加 1；elapsed_ms 為這次動作已執行的毫秒數，網頁用來讓畫面上的 LED 與麵包板同步閃。
    """
    with _last_guard:
        data = dict(_last)
    if data['time'] is not None:
        data['time'] = timezone.localtime(data['time']).strftime('%H:%M:%S')
    started = data.pop('started')
    data['elapsed_ms'] = int((time.monotonic() - started) * 1000) if started is not None else None
    data['busy'] = is_busy()
    return data


def _worker(args):
    """背景執行 control-leds.py，結束後釋放鎖。"""
    try:
        result = subprocess.run([sys.executable or 'python3', str(LEDS_SCRIPT), *args],
                                cwd=settings.BASE_DIR, capture_output=True, text=True,
                                timeout=60)
        if result.returncode != 0:
            logger.error('Python回傳錯誤訊息 %s', result.stderr)
        else:
            lines = result.stdout.strip().splitlines()
            if lines:
                logger.info(json.loads(lines[0]).get('message'))
    except Exception as e:  # 包含逾時與找不到 Python 等情況
        logger.error('Python回傳錯誤訊息 %s', e)
    finally:
        _lock.release()


def run(cmd, *extra, source='手動', message=None):
    """嘗試執行一個 LED 命令。

    參數 cmd 為 '1'~'5'、'7'~'10'；extra 為額外參數（'beep' 響蜂鳴器）；
    source 記錄是誰觸發的（'手動' 或 '自動'）；message 可改寫顯示的訊息（例如水質異常同樣用紅燈快閃）。
    回傳 (是否已開始執行, 要顯示的訊息)。若已有動作在執行，不會排隊，直接回傳 False。
    """
    if cmd not in LED_MESSAGES:
        return False, '無效的命令!'
    if not _lock.acquire(blocking=False):
        return False, 'LED燈正在執行中，請稍候!'
    message = message or LED_MESSAGES[cmd]
    with _last_guard:
        _last.update(cmd=cmd, message=message, source=source, time=timezone.now(),
                     seq=_last['seq'] + 1, started=time.monotonic(), beep='beep' in map(str, extra))
    threading.Thread(target=_worker, args=([cmd, *map(str, extra)],), daemon=True).start()
    return True, message
