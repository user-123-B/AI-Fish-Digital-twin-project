#!/usr/bin/env python3
# ============================================================================
# 檔案 File：gpio_common.py
# 中文：GPIO 腳位共用設定：RGB（共陽極、藍燈 GPIO23）、蜂鳴器 GPIO12 與音符
# English: Shared GPIO settings: RGB (common anode, blue on GPIO23), buzzer on GPIO12 and tone tables
# 執行／位置 Usage：被 control-leds.py、control-feeder.py 匯入
# ============================================================================
# gpio_common.py
# control-leds.py（8 顆 LED＋蜂鳴器）與 control-feeder.py（投餵馬達＋RGB 藍燈）共用的腳位與蜂鳴器設定。
# 換蜂鳴器模組、RGB 改共陽極時，只要改這個檔案。

import time

# 排隊鎖：同一時間只讓一個程式使用蜂鳴器（新版 Pi OS 的 lgpio 不允許兩個程式同時占用同一支腳位）
LOCK_FILE = '/tmp/control-leds.lock'

# RGB LED（共陽極）：只在投餵時亮藍燈，所以只接兩支腳：最長腳（共陽 +）直接接 3.3 V；
#   藍腳串 150 Ω 接 GPIO23（實體 16），輸出低電位才亮。紅、綠腳不接，程式也不使用其他腳位
RGB_B = 23
RGB_PINS = [RGB_B]
RGB_COMMON_ANODE = True       # 共陰極 RGB（共用腳接 GND，色腳輸出高電位才亮）改成 False

# 無源蜂鳴器：訊號 = GPIO12（PWM 改變頻率發出不同音高）
#   標示 VCC / I/O / GND、板上有一顆三腳電晶體（9012 / S8550）→ 低電平觸發，改成 True
#   標示 S / - （KY-006）→ 沒有電晶體，維持 False
BUZZER_PIN = 12
BUZZER_ACTIVE_LOW = False

# 音名頻率（Hz）
DO, MI, SOL, LA4, MI4 = 523, 659, 784, 440, 330
DING_DONG = [(SOL, 0.25), (DO, 0.4)]          # 投餵中：叮咚


def buzzer_idle(GPIO):
    """蜂鳴器不響時的電位（低電平觸發模組待機要保持高電位）。"""
    return GPIO.HIGH if BUZZER_ACTIVE_LOW else GPIO.LOW


def play(GPIO, notes):
    """無源蜂鳴器依序播放音符；notes 為 [(頻率Hz, 秒數), ...]，頻率 0 代表休止。呼叫前需先 setup BUZZER_PIN。"""
    pwm = GPIO.PWM(BUZZER_PIN, 440)
    try:
        for freq, sec in notes:
            if freq:
                pwm.ChangeFrequency(freq)
                pwm.start(50)
            time.sleep(sec)
            pwm.stop()
            GPIO.output(BUZZER_PIN, buzzer_idle(GPIO))
            time.sleep(0.02)
    finally:
        pwm.stop()
        GPIO.output(BUZZER_PIN, buzzer_idle(GPIO))


def rgb_level(GPIO, on):
    """RGB 單色的開／關電位（共陽極時相反）。"""
    return (GPIO.LOW if on else GPIO.HIGH) if RGB_COMMON_ANODE else (GPIO.HIGH if on else GPIO.LOW)
