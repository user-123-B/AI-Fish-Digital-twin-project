#!/usr/bin/env python3
# ============================================================================
# 檔案 File：control-feeder.py
# 中文：投餵器控制：送「FEED n」給 Arduino 轉動 SG90，投餵時 RGB 亮藍燈＋叮咚；也可單獨測試 RGB
# English: Feeder control: sends "FEED n" to the Arduino to turn the SG90, lights the RGB blue with a chime; can also test the RGB alone
# 執行／位置 Usage：樹莓派：python control-feeder.py 3 ／ --rgb-test
# ============================================================================
# control-feeder.py
# 功能：讓 SG90 伺服馬達（模擬投餵器）轉動指定次數，最後一行以 JSON 印出結果 {"ok": true/false, "message": ...}。
# 使用方式：python3 control-feeder.py <轉動次數 1~20> [--mode serial|gpio] [--port /dev/serial0]
#
# 兩種模式：
#   serial（預設）：送 "FEED n" 給 Arduino（arduino/feeder_uno），等 Arduino 回報 "DONE n" 才算成功。
#                   Arduino 用硬體計時 PWM 控制馬達，且轉完會回報 → 樹莓派能確認真的有投。
#   gpio          ：樹莓派直接從 GPIO18 送 PWM（Arduino 出問題時的備援；SG90 黃線要改接 GPIO18）。
#
# 投餵中：RGB 只亮藍燈（恆亮）＋蜂鳴器「叮咚」，接著馬達轉動，轉完才熄藍燈；手動、自動投餵都一樣。
#         不在樹莓派上（沒有 RPi.GPIO）時自動略過燈號與聲音，馬達照常。
#
# 結束碼：0 = 成功（serial 模式代表已收到 DONE）；1 = 參數錯誤；2 = 投餵失敗或沒有回報。

import argparse
import fcntl
import json
import sys
import time

from gpio_common import (BUZZER_PIN, BUZZER_ACTIVE_LOW, DING_DONG, LOCK_FILE, RGB_B, RGB_COMMON_ANODE, RGB_PINS,
                         buzzer_idle, play, rgb_level)

TURN_SECONDS = 0.6          # 每次轉到定位的等待時間（Arduino 端相同）
MAX_TURNS = 20


def done(ok, message):
    print(json.dumps({'ok': ok, 'message': message}, ensure_ascii=False))
    sys.exit(0 if ok else 2)


def feed_serial(turns, port):
    """送指令給 Arduino，等待 ACK 與 DONE。"""
    try:
        import serial                                   # pyserial
    except ImportError:
        done(False, '缺少 pyserial：pip install pyserial')
    try:
        ser = serial.Serial(port, 9600, timeout=0.2)
    except Exception as e:                              # 序列埠沒開、路徑錯誤、沒有權限
        done(False, f'無法開啟序列埠 {port}：{e}')
    with ser:
        ser.reset_input_buffer()
        ser.write(f'FEED {turns}\n'.encode())
        deadline = time.monotonic() + turns * TURN_SECONDS * 2 + TURN_SECONDS + 3   # 轉動時間 + 餘裕
        acked = False
        while time.monotonic() < deadline:
            line = ser.readline().decode(errors='ignore').strip()
            if not line:
                continue
            if line == f'ACK {turns}':
                acked = True
            elif line == f'DONE {turns}':
                done(True, f'Arduino 回報完成：轉動 {turns} 次')
            elif line.startswith('ERR'):
                done(False, f'Arduino 拒絕指令：{line}')
        done(False, 'Arduino 已收到指令但沒有回報完成' if acked else 'Arduino 沒有回應（檢查接線、序列埠設定與 Arduino 電源）')


def feed_gpio(turns):
    """備援：樹莓派直接從 GPIO18 送 50 Hz PWM（脈衝 0.5~2.5 ms = 0°~180°）。"""
    import fcntl
    import RPi.GPIO as GPIO
    servo_pin = 18
    lock = open(LOCK_FILE, 'w')                        # 與 control-leds.py 共用排隊鎖，避免同時操作 GPIO
    fcntl.flock(lock, fcntl.LOCK_EX)

    def duty(angle):
        return 2.5 + angle / 180 * 10

    GPIO.setwarnings(False)
    GPIO.setmode(GPIO.BCM)
    GPIO.setup(servo_pin, GPIO.OUT)
    pwm = GPIO.PWM(servo_pin, 50)
    try:
        _ding_dong_now(GPIO)                            # 已拿到排隊鎖，直接播「叮咚」
        pwm.start(duty(0))
        time.sleep(TURN_SECONDS)
        for _ in range(turns):
            pwm.ChangeDutyCycle(duty(180))
            time.sleep(TURN_SECONDS)
            pwm.ChangeDutyCycle(duty(0))
            time.sleep(TURN_SECONDS)
        pwm.ChangeDutyCycle(0)
        time.sleep(0.1)
    finally:
        pwm.stop()
        GPIO.cleanup(servo_pin)
    done(True, f'GPIO18 轉動 {turns} 次（備援模式，無回報確認）')


# ============================================================ 投餵中：RGB 藍燈＋叮咚
def _gpio():
    """取得 RPi.GPIO；不在樹莓派上（電腦測試）時回傳 None。"""
    try:
        import RPi.GPIO as GPIO
        GPIO.setwarnings(False)
        GPIO.setmode(GPIO.BCM)
        return GPIO
    except Exception:
        return None


class BlueLight:
    """投餵中：RGB 只亮藍燈（恆亮，紅、綠腳輸出低電位保持熄滅），馬達轉完才熄。"""

    def __init__(self, GPIO):
        self.GPIO = GPIO

    def start(self):
        GPIO = self.GPIO
        try:
            GPIO.setup(RGB_PINS, GPIO.OUT, initial=rgb_level(GPIO, False))
            GPIO.output(RGB_B, rgb_level(GPIO, True))
            return True
        except Exception:
            return False

    def stop(self):
        try:
            self.GPIO.output(RGB_PINS, rgb_level(self.GPIO, False))
            if not RGB_COMMON_ANODE:                    # 共陽極時保持「熄滅」電位輸出（不 cleanup），避免腳位變成輸入後 RGB 微亮
                self.GPIO.cleanup(RGB_PINS)
        except Exception:
            pass


def _ding_dong_now(GPIO):
    try:
        GPIO.setup(BUZZER_PIN, GPIO.OUT, initial=buzzer_idle(GPIO))
        play(GPIO, DING_DONG)
    except Exception:
        pass
    finally:
        try:
            if not BUZZER_ACTIVE_LOW:
                GPIO.cleanup(BUZZER_PIN)
        except Exception:
            pass


def ding_dong(GPIO, wait=5):
    """先「叮咚」再轉馬達：蜂鳴器若正被 control-leds.py 使用（例如自動模式剛亮綠燈），等它播完（最多 wait 秒），
    等不到就略過聲音直接投餵。這樣藍燈、叮咚、馬達轉動三者同步。"""
    lock = open(LOCK_FILE, 'w')
    end = time.monotonic() + wait
    try:
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > end:
                    return
                time.sleep(0.1)
        _ding_dong_now(GPIO)
    finally:
        lock.close()                                    # 關檔同時釋放鎖


RGB_TEST_SECONDS = 2.5


def rgb_test():
    """網頁「投餵中」的測試鈕：RGB 只亮藍燈並「叮咚」，約 2.5 秒後熄滅；不送指令給 Arduino、馬達不轉。"""
    GPIO = _gpio()
    if GPIO is None:
        done(False, '不在樹莓派上，無法測試 RGB')
    blue = BlueLight(GPIO)
    lit = blue.start()
    try:
        ding_dong(GPIO)
        time.sleep(RGB_TEST_SECONDS)
    finally:
        if lit:
            blue.stop()
    done(lit, 'GPIO25 已送出藍燈訊號 2.5 秒＋叮咚（樹莓派無法偵測燈有沒有真的亮，請目視確認）' if lit else 'RGB 腳位設定失敗')


def main():
    ap = argparse.ArgumentParser(description='SG90 投餵器')
    ap.add_argument('turns', type=int, nargs='?', default=0)
    ap.add_argument('--rgb-test', action='store_true', help='只測試 RGB 藍燈＋叮咚，不轉馬達')
    ap.add_argument('--mode', choices=['serial', 'gpio'], default='serial')
    ap.add_argument('--port', default='/dev/serial0')
    args = ap.parse_args()
    if args.rgb_test:
        rgb_test()
    if not 1 <= args.turns <= MAX_TURNS:
        print(json.dumps({'ok': False, 'message': f'轉動次數需介於 1~{MAX_TURNS}'}, ensure_ascii=False))
        sys.exit(1)
    GPIO = _gpio()
    blue = BlueLight(GPIO) if GPIO is not None else None
    lit = blue is not None and blue.start()           # 馬達轉動期間 RGB 藍燈恆亮
    try:
        if args.mode == 'serial':
            if GPIO is not None:
                ding_dong(GPIO)
            feed_serial(args.turns, args.port)
        else:
            feed_gpio(args.turns)
    finally:                                            # 成功、失敗（done 會 sys.exit）都會關藍燈
        if lit:
            blue.stop()


if __name__ == '__main__':
    main()
