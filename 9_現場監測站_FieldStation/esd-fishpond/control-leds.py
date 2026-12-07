#!/usr/bin/env python3
# ============================================================================
# 檔案 File：control-leds.py
# 中文：LED 與蜂鳴器控制：8 顆 LED 依估測狀態閃燈，無源蜂鳴器發出對應提示音
# English: LED and buzzer control: the 8 LEDs show the estimate status and the passive buzzer plays the matching tone
# 執行／位置 Usage：樹莓派：python control-leds.py 5
# ============================================================================
# control-leds.py
# 功能：接收命令 (1~5、7~10)，控制 Raspberry Pi 的 8 顆 LED 與無源蜂鳴器，並以 JSON 字串印出執行中的訊息。
#       RGB LED 只在投餵時亮藍燈，由 control-feeder.py 控制（馬達轉多久就亮多久），這裡不碰 RGB。
# 使用方式：python3 control-leds.py <cmd> [beep]
#   原專案（手動模式）：1 = 閃爍奇數燈4次   2 = 閃爍偶數燈4次   3 = PWM LED燈4次   4 = 跑馬燈來回2次
#   5~10 = 魚池估測可信度燈號（自動模式由系統執行；手動模式可預覽）：
#   5  = 綠燈漸亮後恆亮      → 估測可信（可投餵）            蜂鳴器：上行三音 Do-Mi-Sol
#   7  = 紅燈快速閃爍        → 體型異常（危險，暫停投餵）    蜂鳴器：高低交替警報
#   8  = 黃燈呼吸            → 等待量測資料                  蜂鳴器：低音長音 1 聲
#   9  = 黃燈流水（左→右）   → 量測中                        蜂鳴器：短促「滴」1 聲
#   10 = 黃燈雙閃            → 樣本不足（不可信，暫停投餵）  蜂鳴器：中音兩聲
#   加上參數 beep 才會響蜂鳴器（自動模式只在狀態改變時響，避免每 10 秒響一次）。
#
# LED 顏色配置（麵包板由左到右第 1~8 顆）：
#   綠色：第 1、4、7 顆（GPIO17、5、19）
#   黃色：第 2、5、8 顆（GPIO27、6、26）
#   紅色：第 3、6 顆　　（GPIO22、13）
# 無源蜂鳴器：訊號 = GPIO12（腳位與模組種類設定在 gpio_common.py）

# 內建模組
import json
import sys
import threading
import time

# Raspberry Pi GPIO
import RPi.GPIO as GPIO
import fcntl

from gpio_common import BUZZER_PIN, BUZZER_ACTIVE_LOW, LOCK_FILE, DO, MI, SOL, LA4, MI4, buzzer_idle, play

# 排隊鎖：確保同一時間只有一個 control-leds.py 在操作 GPIO。
# 新版 Pi OS 的 GPIO 函式庫（lgpio）不允許兩個程式同時占用同一組腳位，
# 若同時執行會出現 'GPIO not allocated' 錯誤，因此後到的程式在這裡等待前一個結束。
_lock = open(LOCK_FILE, 'w')
fcntl.flock(_lock, fcntl.LOCK_EX)

# 關閉「腳位已被使用」等警告訊息
GPIO.setwarnings(False)
# 使用 BCM 編號指定 GPIO 腳位，而非排針實體腳位編號。
GPIO.setmode(GPIO.BCM)

# 依 LED 由左至右的順序列出接線腳位；調整接線時需同步更新此表。
LED_PINS = [17, 27, 22, 5, 6, 13, 19, 26]
LED_PIN1 = 17
LED_PIN2 = 27
LED_PIN3 = 22
LED_PIN4 = 5
LED_PIN5 = 6
LED_PIN6 = 13
LED_PIN7 = 19
LED_PIN8 = 26

# 依顏色分組（對應上方 LED_PIN1~8）
GREEN_PINS = [LED_PIN1, LED_PIN4, LED_PIN7]    # 綠：正常
YELLOW_PINS = [LED_PIN2, LED_PIN5, LED_PIN8]   # 黃：注意
RED_PINS = [LED_PIN3, LED_PIN6]                # 紅：危險

BUZZER_IDLE = buzzer_idle(GPIO)

# 將所有 LED 與蜂鳴器設為輸出（預設關閉）
GPIO.setup(LED_PINS, GPIO.OUT)
GPIO.setup(BUZZER_PIN, GPIO.OUT, initial=BUZZER_IDLE)

def Play(notes):
	"""無源蜂鳴器依序播放音符（共用 gpio_common.play）。"""
	play(GPIO, notes)

# 各狀態的聲音（與燈號閃法對應）
SOUNDS = {
	'5':  [(DO, 0.15), (MI, 0.15), (SOL, 0.3)],                       # 估測可信：上行三音
	'7':  [(880, 0.2), (587, 0.2)] * 4,                                # 體型異常：高低交替警報
	'8':  [(MI4, 0.5)],                                                # 等待資料：低音長音
	'9':  [(1000, 0.06)],                                              # 量測中：短促「滴」
	'10': [(LA4, 0.12), (0, 0.12), (LA4, 0.12)],                       # 樣本不足：中音兩聲（同雙閃）
}

def Beep_Async(cmd):
	"""另開執行緒播放聲音，讓聲音與燈號同時進行；回傳執行緒以便最後等待結束。"""
	t = threading.Thread(target=Play, args=(SOUNDS[cmd],))
	t.start()
	return t


def Blink_Odd_LEDs():
	"""閃爍奇數編號的 LED（1,3,5,7）"""
	for count in range(0, 4):
		# 開啟奇數 LED
		GPIO.output(LED_PIN1, GPIO.HIGH)
		GPIO.output(LED_PIN3, GPIO.HIGH)
		GPIO.output(LED_PIN5, GPIO.HIGH)
		GPIO.output(LED_PIN7, GPIO.HIGH)
		time.sleep(0.2)
		# 關閉奇數 LED
		GPIO.output(LED_PIN1, GPIO.LOW)
		GPIO.output(LED_PIN3, GPIO.LOW)
		GPIO.output(LED_PIN5, GPIO.LOW)
		GPIO.output(LED_PIN7, GPIO.LOW)
		time.sleep(0.2)

	# 清除 GPIO 設定

def Blink_Even_LEDs():
	"""閃爍偶數編號的 LED（2,4,6,8）"""
	for count in range(0, 4):
		# 同時點亮偶數位置的四顆 LED。
		GPIO.output(LED_PIN2, GPIO.HIGH)
		GPIO.output(LED_PIN4, GPIO.HIGH)
		GPIO.output(LED_PIN6, GPIO.HIGH)
		GPIO.output(LED_PIN8, GPIO.HIGH)
		time.sleep(0.2)
		# 關閉偶數位置的 LED，形成一次閃爍週期。
		GPIO.output(LED_PIN2, GPIO.LOW)
		GPIO.output(LED_PIN4, GPIO.LOW)
		GPIO.output(LED_PIN6, GPIO.LOW)
		GPIO.output(LED_PIN8, GPIO.LOW)
		time.sleep(0.2)


def PWM_LEDs():
	"""以 PWM 方式漸亮/漸暗所有 LED（示範用）"""
	# 為每個 LED 建立 50 Hz PWM 通道，以控制亮度。
	pwm1 = GPIO.PWM(LED_PIN1, 50)
	pwm2 = GPIO.PWM(LED_PIN2, 50)
	pwm3 = GPIO.PWM(LED_PIN3, 50)
	pwm4 = GPIO.PWM(LED_PIN4, 50)
	pwm5 = GPIO.PWM(LED_PIN5, 50)
	pwm6 = GPIO.PWM(LED_PIN6, 50)
	pwm7 = GPIO.PWM(LED_PIN7, 50)
	pwm8 = GPIO.PWM(LED_PIN8, 50)

	# 啟動 PWM（初始佔空比 0）
	pwm1.start(0)
	pwm2.start(0)
	pwm3.start(0)
	pwm4.start(0)
	pwm5.start(0)
	pwm6.start(0)
	pwm7.start(0)
	pwm8.start(0)

	try:
		for count in range(0, 4):
			# 緩慢增加亮度
			for dc in range(0, 101, 10):
				pwm1.ChangeDutyCycle(dc)
				pwm2.ChangeDutyCycle(dc)
				pwm3.ChangeDutyCycle(dc)
				pwm4.ChangeDutyCycle(dc)
				pwm5.ChangeDutyCycle(dc)
				pwm6.ChangeDutyCycle(dc)
				pwm7.ChangeDutyCycle(dc)
				pwm8.ChangeDutyCycle(dc)
				time.sleep(0.05)
			# 緩慢降低亮度
			for dc in range(100, -1, -10):
				pwm1.ChangeDutyCycle(dc)
				pwm2.ChangeDutyCycle(dc)
				pwm3.ChangeDutyCycle(dc)
				pwm4.ChangeDutyCycle(dc)
				pwm5.ChangeDutyCycle(dc)
				pwm6.ChangeDutyCycle(dc)
				pwm7.ChangeDutyCycle(dc)
				pwm8.ChangeDutyCycle(dc)
				time.sleep(0.05)
	finally:
		# 停止 PWM 並清除 GPIO 設定
		pwm1.stop()
		pwm2.stop()
		pwm3.stop()
		pwm4.stop()
		pwm5.stop()
		pwm6.stop()
		pwm7.stop()
		pwm8.stop()

def Run_LEDs():
	"""執行跑馬燈（由左到右再由右到左）"""
	# 重複兩回合，先由第 1 顆走到第 8 顆，再反向走回。
	for count in range(0, 2):
		for i in range(0, 8):
			GPIO.output(LED_PINS[i], GPIO.HIGH)
			time.sleep(0.05)
			# 關掉所有 LED
			GPIO.output(LED_PINS, GPIO.LOW)
			time.sleep(0.05)

		for i in range(6, -1, -1):
			GPIO.output(LED_PINS[i], GPIO.HIGH)
			time.sleep(0.05)
			GPIO.output(LED_PINS, GPIO.LOW)
			time.sleep(0.05)


# ======================= 魚池估測可信度燈號（命令 5、7~10） =======================

def Green_OK():
	"""估測可信：3 顆綠燈以 PWM 由暗漸亮，再恆亮 2 秒後熄滅。"""
	pwms = [GPIO.PWM(pin, 100) for pin in GREEN_PINS]
	for pwm in pwms:
		pwm.start(0)
	try:
		for dc in range(0, 101, 5):         # 約 1 秒漸亮
			for pwm in pwms:
				pwm.ChangeDutyCycle(dc)
			time.sleep(0.05)
		time.sleep(2)                       # 恆亮 2 秒
	finally:
		for pwm in pwms:
			pwm.stop()

def Red_Fast():
	"""體型異常：2 顆紅燈快速閃爍 8 次，暫停投餵、需檢查魚群或鏡頭。"""
	for count in range(0, 8):
		GPIO.output(RED_PINS, GPIO.HIGH)
		time.sleep(0.12)
		GPIO.output(RED_PINS, GPIO.LOW)
		time.sleep(0.12)

def Yellow_Breath():
	"""等待量測資料：3 顆黃燈以 PWM 緩慢呼吸 2 次。"""
	pwms = [GPIO.PWM(pin, 100) for pin in YELLOW_PINS]
	for pwm in pwms:
		pwm.start(0)
	try:
		for count in range(0, 2):
			for dc in list(range(0, 101, 5)) + list(range(100, -1, -5)):
				for pwm in pwms:
					pwm.ChangeDutyCycle(dc)
				time.sleep(0.04)
	finally:
		for pwm in pwms:
			pwm.stop()

def Yellow_Flow():
	"""量測中：3 顆黃燈由左到右依序亮起（像水流），重複 4 次。"""
	for count in range(0, 4):
		for pin in YELLOW_PINS:
			GPIO.output(pin, GPIO.HIGH)
			time.sleep(0.15)
			GPIO.output(pin, GPIO.LOW)
		time.sleep(0.1)

def Yellow_Double():
	"""樣本不足：3 顆黃燈「閃、閃、停」雙閃，重複 3 次，估測尚不可信。"""
	for count in range(0, 3):
		for k in range(0, 2):
			GPIO.output(YELLOW_PINS, GPIO.HIGH)
			time.sleep(0.12)
			GPIO.output(YELLOW_PINS, GPIO.LOW)
			time.sleep(0.12)
		time.sleep(0.5)

# 讀取 Django 子程序傳入的命令編號；缺少參數時回傳 JSON 錯誤。
if len(sys.argv) < 2:
	print(json.dumps({"message": "無效的命令!"}))
	sys.exit(1)

command = sys.argv[1]
extra = sys.argv[2:]
beep = 'beep' in extra

# 狀態燈號：訊息、閃法函式
STATES = {
	'5':  ('綠燈恆亮：估測可信!', Green_OK),
	'7':  ('紅燈快閃：體型異常!', Red_Fast),
	'8':  ('黃燈呼吸：等待量測資料!', Yellow_Breath),
	'9':  ('黃燈流水：量測中!', Yellow_Flow),
	'10': ('黃燈雙閃：樣本不足!', Yellow_Double),
}
DEMOS = {'1': ('奇數LED燈正在閃爍!', Blink_Odd_LEDs), '2': ('偶數LED燈正在閃爍!', Blink_Even_LEDs),
         '3': ('正用PWM驅動LED燈!', PWM_LEDs), '4': ('LED正在執行跑馬燈!', Run_LEDs)}

# 以命令編號選擇動作；輸出訊息供 Django 讀取並顯示。
sound = None
try:
	if command in DEMOS:
		message, action = DEMOS[command]
		print(json.dumps({"message": message}, ensure_ascii=False))
		action()
	elif command in STATES:
		message, action = STATES[command]
		print(json.dumps({"message": message}, ensure_ascii=False), flush=True)
		if beep:
			sound = Beep_Async(command)     # 聲音與燈號同時開始
		action()
	else:
		print(json.dumps({"message": "無效的命令!"}))
finally:
	if sound is not None:
		sound.join()
	if BUZZER_ACTIVE_LOW:
		# 低電平觸發模組：蜂鳴器腳維持高電位（不放開），其餘腳位清除
		GPIO.output(BUZZER_PIN, GPIO.HIGH)
		GPIO.cleanup(LED_PINS)
	else:
		GPIO.cleanup()
