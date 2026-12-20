# 魚池現場監測站（樹莓派 4 × 專題後端）

> 1151 嵌入式系統設計　資工系 4B　張育嘉 B2202803
> 以作業 1（Django + LED）為基礎，作為專題「基於AI影像辨識之虛擬魚隻體型估測與智慧監測系統」的現場端。
> 硬體只保留「估測 → 判斷 → 動作」主線需要的：樹莓派 4（判斷）、LED（可信度燈號）＋RGB LED（投餵藍燈）、無源蜂鳴器（狀態提示音）、Arduino UNO＋SG90（投餵器控制器）。
> 不接螢幕：現場人員用平板或手機掃 QR Code 開啟監測站網頁（樹莓派開機自動啟動）。

```
專題後端（電腦）──HTTP──▶ 樹莓派 4：判斷可信度、算投餵量 ──GPIO──▶ LED 燈號
                                   │  UART "FEED n"
                                   ▼
                          Arduino UNO：硬體 PWM 轉 SG90 ──回報 "DONE n"──▶ 樹莓派記為「已確認投餵」
```

## 1. 做什麼

專題後端（電腦上的 `03_flask_backend.py`）每完成一批量測，就能算出整批魚的平均體長、平均體重、估計總重與合格樣本數。
樹莓派每 10 秒讀取一次 `/api/batch/results`，**判斷這個估測能不能相信**，用 LED 燈號告訴現場人員，並且**只有估測可信時才投餵**。

| 狀態 | 判斷條件 | LED 燈號 | 蜂鳴器（無源） | 投餵 |
|---|---|---|---|---|
| ✅ 估測可信 | 合格樣本 ≥ 30 且平均體長在 13～40 cm | 🟢 綠燈漸亮恆亮（命令 5） | 上行三音 Do-Mi-Sol | 新批次完成時自動投餵 |
| 📉 樣本不足 | 合格樣本 < 30 | 🟡 黃燈雙閃（命令 10） | 中音兩聲（同雙閃） | 暫停，記錄原因 |
| ⏳ 量測中 | 後端正在收集樣本 | 🟡 黃燈流水（命令 9） | 短促「滴」一聲 | — |
| ⌛ 等待資料 | 尚無完成的批次（讀不到後端時也顯示此狀態） | 🟡 黃燈呼吸（命令 8） | 低音長音一聲 | — |
| 🚨 體型異常 | 平均體長超出正常範圍 | 🔴 紅燈快閃（命令 7） | 高低交替警報 | 暫停，記錄原因 |
| 🍽️ 投餵中 | 馬達轉動中（手動、自動投餵都一樣） | 🔵 RGB 只亮藍燈（恆亮），馬達轉完才熄（control-feeder.py） | 「叮咚」 | — |

- 蜂鳴器**只在狀態改變時響**（例如由「量測中」變成「估測可信」），同一狀態每 10 秒重複亮燈時不響；手動模式按「測試」會連同聲音一起播放。
- 8 顆 LED 用顏色＋閃法區分狀態；RGB 只在投餵時亮藍燈（恆亮），從送出指令到 Arduino 回報 DONE 才熄滅，看到藍燈就代表馬達正在轉。

- 投餵量 = 估計總重 × 投餵率；伺服馬達轉動次數 = 投餵量 ÷ 每轉投餵量（預設 5 g），至少 1、至多 10 次。
  - 估計總重 = 估測平均體重 × 放養尾數（養殖場放養時已知尾數）。
  - 投餵率依**估測平均體重**查 FAO 吳郭魚精養投餵表（[Table 28](https://www.fao.org/fileadmin/user_upload/affris/docs/tilapiaT28.pdf)），每區間取中間值：

    | 平均體重 | 1–5 g | 5–20 g | 20–100 g | 100–250 g | >250 g |
    |---|---|---|---|---|---|
    | FAO 建議（% 體重/日） | 10–6 | 6–4 | 4–3 | 3–2 | 2–1.5 |
    | 本系統採用 | 8 | 5 | 3.5 | 2.5 | 1.75 |

    也就是估測的體重同時決定「投多少比例」與「總量」；取消勾選查表則用固定投餵率（預設 2%）。
  - 應投量超過單次上限（預設 10 轉 × 5 g）時，本次只投上限的量，畫面與投餵紀錄會標示「其餘分次投餵」。
- 啟動前就已完成的批次只記錄、不補投餵；同一批不會重複投餵。
- 門檻、投餵參數、後端網址都可以在網頁「設定」修改。
- 限制：可信度只能排除「樣本不足」與「明顯異常」；資料本身看不出的系統性偏差（專題測試組最大 8.7%）仍需定期撈幾尾實測校正（分析見專題 `8_實驗結果_Results\報告書分析_ReportAnalysis\邏輯補強分析結果.txt`）。

### 網頁（平板／手機／筆電開 `http://<樹莓派IP>:8000/`，分 6 頁）

上方文字分頁、左右兩側箭頭、鍵盤 ← → 都能切換（平板、手機可左右滑）：

| 頁面 | 內容 |
|---|---|
| 即時狀態 | 估測可信度、最新一批體長／體重／總重／合格樣本；下方六座警示燈（目前狀態亮燈並依麵包板閃法閃爍，點燈看說明，手動模式可直接測試） |
| AI 畫面 | Unity 虛擬魚池 YOLOv8 偵測畫面（即時／非即時標示）、體長分布 |
| 水質 | 溶氧、pH、水溫、濁度、TDS 每 10 秒一筆（目前為模擬感測器）、趨勢圖（含注意／危險界線）、展示情境切換；水質異常時優先亮紅燈、暫停投餵 |
| 投餵 | 依 FAO 投餵率算出的應投量與轉動次數；投餵器動畫（只有馬達真的在轉才轉葉片、丟出飼料、魚游過來）；投餵紀錄（Arduino 確認結果） |
| 批次趨勢 | 各批平均體長趨勢與明細 |
| 系統設定 | 參數設定；麵包板 8 顆 LED＋RGB＋蜂鳴器動畫（硬體閃燈、亮藍燈、發聲時跟著動，自動模式依可信度、手動模式依測試鈕）；自動／手動模式、燈號對照與測試（含 RGB 藍燈＋叮咚測試，馬達不轉）、事件紀錄 |

字體為標楷體（英數字 Times New Roman）。樹莓派要先裝楷書字型，否則中文會變成黑體：
`sudo apt install fonts-arphic-ukai`

## 2. 接線

![新舊接線對照](接線圖_新舊對照.png)

| 元件 | 接到 |
|---|---|
| LED 1～8（綠黃紅綠黃紅綠黃） | 樹莓派 GPIO 17、27、22、5、6、13、19、26（實體 11、13、15、29、31、33、35、37），各串 150 Ω 電阻 |
| RGB LED（共陽極）藍腳 | 最長腳（共陽 +）接樹莓派 3.3 V（實體 17 或 1）；藍腳串 150 Ω 接 GPIO23（實體 16）；紅、綠腳不接（只亮藍燈）。換成共陰極 RGB 時，共用腳改接 GND，並把 `gpio_common.py` 的 `RGB_COMMON_ANODE` 改成 `False` |
| 三腳無源蜂鳴器模組 I/O（或 S） | 樹莓派 GPIO12（實體 32） |
| 蜂鳴器 VCC（或 +，中間腳） | 樹莓派 **3.3 V**（實體 17），不要接 5 V |
| 蜂鳴器 GND（或 −） | 樹莓派 GND（實體 34） |
| SG90 黃線（訊號） | **Arduino D9** |
| SG90 橘線（5 V，中間那條） | Arduino 5V |
| SG90 棕線（GND） | Arduino GND |
| 樹莓派 GPIO14 TXD（實體 8） | Arduino D10（直接接） |
| Arduino D11 | 分壓後接樹莓派 GPIO15 RXD（實體 10），見下圖 |
| Arduino GND | 樹莓派 GND（共地，一定要接） |
| Arduino USB | 手機充電器（或電腦），**不要插樹莓派** |

Arduino D11 輸出 5 V，樹莓派 GPIO 只能 3.3 V，要用 3 顆 150 Ω 電阻分壓（就是 LED 用的那種）：

```
Arduino D11 ──[150Ω]──┬──▶ 樹莓派 GPIO15 RXD（實體 10）     5 V × 300 / 450 ≈ 3.3 V
                      [150Ω]
                      [150Ω]
                       │
                      GND
```

（也可以用 1 kΩ＋2 kΩ、10 kΩ＋20 kΩ，只要「下面」是「上面」的 2 倍）

麵包板實際插法（R1：20c↔24c、R2：24b↔28b、R3：28a↔左邊 − 排；D11 線插 20e、樹莓派 RX 線插 24e）：

![麵包板分壓接法](麵包板分壓接法.png)

**用 T-Cobbler Plus 時**（樹莓派腳位已拉到麵包板，直接接印著 TXD／RXD／GND 的那排）：

![T-Cobbler 分壓接法](T-Cobbler分壓接法.png)

- **LED 為什麼 8 顆**：三色分組（綠 3、黃 3、紅 2），每種狀態用一組顏色＋不同閃法表示；原理上 3 顆就夠，8 顆沿用課程作業接線，同色多顆比較醒目。
- **RGB 與蜂鳴器**：要用**無源**蜂鳴器（有源蜂鳴器只能固定一個音，無法發出不同音高）。三腳模組若標示 VCC／I/O／GND 且板上有三腳電晶體（低電平觸發），把 `gpio_common.py` 的 `BUZZER_ACTIVE_LOW` 改成 `True`；標示 S／− 的（KY-006）維持 `False`。本專題的 RGB 是共陽極（`RGB_COMMON_ANODE = True`）；換成共陰極時共用腳改接 GND、改成 `False`；藍腳改接別的 GPIO 時，改 `RGB_B` 即可。
- **為什麼馬達交給 Arduino**：
  1. 樹莓派的 RPi.GPIO 是軟體 PWM，受 Linux 排程影響，脈衝會抖、馬達會顫；Arduino 的 Servo 用硬體計時器，脈衝穩定。
  2. Arduino 轉完回報 `DONE n`，樹莓派收到才把投餵紀錄標成「✅ 已確認」，沒回報就標「❌ 未完成」並寫事件。
  3. 故障安全：Arduino 只有收到完整、合法的指令才轉；樹莓派當機或線斷了就不會動。
  4. 馬達的電從 Arduino（充電器）或馬達專用電源來，不經過樹莓派，避免樹莓派電壓下降。
- 備援：Arduino 出問題時，把 SG90 黃線改接樹莓派 GPIO18，網頁「投餵器控制」選「樹莓派 GPIO18」即可（沒有回報確認）。

**供電**：樹莓派用 5 V 3 A 電源；檢查 `vcgencmd get_throttled` 應為 `throttled=0x0`。

### 2.1 Arduino 燒錄（只要做一次）

1. 電腦裝 Arduino IDE，用 USB 接 Arduino，開啟 `arduino/feeder_uno/feeder_uno.ino`。
2. 工具 → 開發板選「Arduino Uno」、序列埠選對應的 COM，按「上傳」（Servo、SoftwareSerial 都是內建函式庫）。
3. 測試：開「序列埠監控視窗」（9600 bps、換行結尾），輸入 `PING` 應回 `PONG`；輸入 `FEED 2`，馬達轉 2 次並回 `ACK 2`、`DONE 2`。
4. 上傳好後 USB 改插手機充電器。

### 2.2 樹莓派開啟 UART（只要做一次）

```bash
sudo raspi-config     # Interface Options → Serial Port → 登入 shell：否 → 序列埠硬體：是
sudo reboot
ls -l /dev/serial0    # 應該看得到
```

## 3. 執行

### 3.1 電腦（專題後端）

1. 雙擊專題資料夾的 `啟動系統_StartSystem.bat`，視窗會顯示本機 IPv4（例如 `10.35.135.55`）。
2. Windows 防火牆要允許 Python 使用目前的網路（手機熱點通常被歸為「公用」），或新增輸入規則開放 TCP 5000。
3. 在樹莓派確認：`curl http://10.35.135.55:5000/health` 有回應 `"status": "ok"`。

### 3.2 樹莓派

用 MobaXterm 把 `esd-fishpond.zip` 上傳到家目錄：

```bash
cd ~
unzip esd-fishpond.zip
cd ~/esd-fishpond
python3 -m venv --system-site-packages .venv      # 讓虛擬環境用得到系統的 RPi.GPIO
source .venv/bin/activate
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py runserver 0.0.0.0:8000
```

1. 平板／手機／筆電開 `http://<樹莓派IP>:8000/`（樹莓派用 `hostname -I` 查 IP，或在筆電執行專題資料夾的 `監測站QR_StationQR.bat` 自動找並產生 QR Code）。
2. 在「模式與設定」確認**專題後端網址**是 `http://<電腦IPv4>:5000`（手機熱點換 IP 就要改），按「儲存設定」。
3. 預設是自動模式：LED 顯示可信度燈號；Unity 開始批次實驗後，每批完成且估測可信就自動投餵。

**開機自動啟動（只要做一次）**：樹莓派沒有螢幕，設定後插電約 30 秒監測站就會自己啟動、當掉也會自動重啟。

```bash
cd ~/esd-fishpond && bash deploy/install_autostart.sh     # 完成後會印出監測站網址
sudo systemctl status esd-fishpond      # 查看狀態
journalctl -u esd-fishpond -f           # 看即時紀錄（Ctrl+C 離開）
sudo systemctl restart esd-fishpond     # 更新程式後重啟
bash deploy/uninstall_autostart.sh      # 取消開機自動啟動
```

**成果展（兩台裝置展示）**：筆電、樹莓派、平板都連同一支手機熱點 → 筆電開 Unity 與儀表板 → 執行 `監測站QR_StationQR.bat` 產生 QR Code → 平板掃描開啟監測站網頁（已執行 `遠端觸控展示_RemoteDemo.bat` 時，同一張圖會再放儀表板的 QR Code）。

### 3.3 單獨測試硬體

| 指令 | 測試 |
|---|---|
| `python control-leds.py 5` | LED 燈號（1～10） |
| `python control-feeder.py 3` | 透過 Arduino 轉 3 次，成功會印 `{"ok": true, "message": "Arduino 回報完成：轉動 3 次"}` |
| `python control-feeder.py 3 --mode gpio` | 備援：樹莓派 GPIO18 直接轉（黃線要改接 GPIO18） |
| `python control-feeder.py --rgb-test` | RGB 只亮藍燈＋「叮咚」約 2.5 秒（馬達不轉；網頁手動模式「投餵中」的測試鈕相同） |
| `python manage.py test devices` | 27 個自動測試（不需要硬體；Arduino 以假序列埠模擬） |

## 4. 展示與報告用的測試情境

| 情境 | 操作 | 預期 |
|---|---|---|
| 估測可信 | 跑一批正常批次（中型或高密度） | 綠燈；新批次完成時自動投餵，投餵紀錄顯示計算式 |
| 樣本不足 | 「可信樣本 ≥」改成 200，或跑合格樣本少的批次 | 黃燈雙閃；投餵紀錄顯示「樣本不足，暫停投餵」 |
| 體型異常 | 「體長上限」改成 20 | 紅燈快閃；按「依最新結果投餵」會被拒絕 |
| 量測中 | Unity 正在跑批次 | 黃燈流水，畫面顯示目前合格樣本數 |
| 投餵確認 | 正常投餵 | 投餵紀錄先顯示「⏳ 等待回報」，Arduino 轉完變「✅ 已確認」 |
| 水質異常 | 「水質」頁按「溶氧不足」或「pH 過高」 | 約 30 秒內數值漸變過去；紅燈快閃、狀態「水質異常」，應投量顯示「目前不投餵」 |
| 水溫偏低 | 「水質」頁按「水溫偏低」 | 黃色「水質注意」；應投量減半，投餵率依據寫明「水溫偏離適溫 × 0.5」 |
| 投餵器故障 | 拔掉 Arduino D10 那條線後按「手動轉 1 次」 | 約 5 秒後顯示「❌ 未完成：Arduino 沒有回應」，事件紀錄寫入警告 |

## 5. 程式結構

| 檔案 | 說明 |
|---|---|
| `devices/fishpond.py` | 讀取專題後端、可信度判斷、投餵量計算、新批次自動投餵 |
| `devices/monitor.py` | 背景迴圈（每 10 秒）：`water.tick()` 讀水質、呼叫 `fishpond.check_once()`、自動模式亮燈 |
| `devices/water.py` | 水質：模擬感測器（日夜變化＋展示情境）、安全範圍判斷、對投餵的影響、同步到專題後端 `POST /api/water`；之後接實體感測器時由 Arduino 送 `WQ,do=..,ph=..` |
| `devices/leds.py`、`control-leds.py` | LED 命令 1～10（同一時間只執行一個） |
| `devices/feeder.py`、`control-feeder.py` | 投餵器：送 `FEED n` 給 Arduino、等 `DONE n`，結果寫回投餵紀錄（備援 GPIO18 模式） |
| `arduino/feeder_uno/feeder_uno.ino` | Arduino 投餵器控制器：接收指令、Servo 硬體 PWM 轉 SG90（D9）、回報 ACK／DONE |
| `devices/views.py`、`urls.py` | 頁面與 API |
| `devices/models.py` | `MonitorConfig` 設定、`BatchRecord` 每批結果、`FeedLog` 投餵（含 Arduino 回報確認）、`EventLog` 事件、`WaterReading` 水質讀值（保留 7 天） |
| `devices/templates/` | `fishpond.html` 主畫面、`_unity_view.html` Unity 畫面、`base.html` 版型 |

API：`GET /api/fish/status`、`POST /api/fish/config`、`POST /api/fish/feed`（`{"plan":true}` 依最新結果、`{"turns":n}` 手動）、`POST /api/fish/refresh`、`GET /api/fish/history`、`GET /api/fish/frame`（Unity 最新一幀與偵測框，代理後端 `/api/sim-latest`）、`POST /api/mode/<auto|manual>`、`POST /control8leds/<1~10>`、`GET /api/events`、`GET /api/hw`（LED、投餵器、RGB 測試是否正在動作、已動作幾毫秒、這次是否發聲；網頁每 0.5 秒讀一次，讓畫面動畫與硬體同步）、`POST /api/rgb/test`（手動模式測試 RGB 藍燈＋叮咚）、`GET /api/water`（最新水質、判斷、趨勢）、`POST /api/water/scenario`（切換模擬情境）。
