# 現場監測站程式（樹莓派）｜Field Station (Raspberry Pi)

Django 網站＋GPIO（LED、RGB、蜂鳴器）＋Arduino 投餵器。資料夾名稱 esd-fishpond 與樹莓派上的 ~/esd-fishpond 相同，不改名。部署：把上一層的 esd-fishpond_1129c.zip 上傳到樹莓派解壓。Django site + GPIO + Arduino feeder; the folder name matches ~/esd-fishpond on the Pi.

| 檔案 File | 中文說明 | English |
|---|---|---|
| `arduino/feeder_uno/feeder_uno.ino` | Arduino 投餵器控制器：收到 FEED n 以硬體 PWM 轉動 SG90，轉完回報 DONE n | Arduino feeder controller: on FEED n drives the SG90 with hardware PWM and replies DONE n |
| `control-feeder.py` | 投餵器控制：送「FEED n」給 Arduino 轉動 SG90，投餵時 RGB 亮藍燈＋叮咚；也可單獨測試 RGB | Feeder control: sends "FEED n" to the Arduino to turn the SG90, lights the RGB blue with a chime; can also test the RGB alone |
| `control-leds.py` | LED 與蜂鳴器控制：8 顆 LED 依估測狀態閃燈，無源蜂鳴器發出對應提示音 | LED and buzzer control: the 8 LEDs show the estimate status and the passive buzzer plays the matching tone |
| `deploy/install_autostart.sh` | 設定樹莓派開機自動啟動監測站（systemd 服務） | Installs the systemd service that starts the station on boot |
| `deploy/uninstall_autostart.sh` | 取消開機自動啟動 | Removes the auto-start service |
| `devices/apps.py` | Django 應用設定：網站啟動時開始背景監控 | Django app config: starts the background monitor when the site starts |
| `devices/feeder.py` | 投餵器背景執行：同一時間只轉一次，結果（Arduino 回報）寫回投餵紀錄；RGB 測試 | Runs the feeder in the background (one at a time) and writes the Arduino confirmation back to the feed log; RGB test |
| `devices/fishpond.py` | 魚池判斷核心：讀取專題後端批次結果、判斷可信度（樣本數、體長範圍）、依 FAO 表計算投餵量、新批次可信才自動投餵 | Pond logic: reads batch results from the backend, judges reliability (sample count, length range), computes feed amount from the FAO table, auto-feeds only trusted new batches |
| `devices/leds.py` | LED 命令排程：手動測試與自動模式共用，同一時間只執行一個燈號 | LED command runner shared by manual tests and auto mode (one pattern at a time) |
| `devices/models.py` | 監測站資料模型：設定、每批結果、投餵紀錄、事件紀錄 | Station data models: settings, batch records, feed log and event log |
| `devices/monitor.py` | 背景監控迴圈：每 10 秒讀後端、判斷狀態、自動模式亮燈與投餵 | Background monitor loop: every 10 s reads the backend, updates status, drives LEDs and feeding in auto mode |
| `devices/templates/_unity_view.html` | Unity 偵測畫面元件：彩色框＝列入量測、灰框＝不列入 | Unity detection view component: colour box = measured, grey box = excluded |
| `devices/templates/base.html` | 網頁共用版型：分頁列、深色模式、字型（標楷體＋Times New Roman） | Shared page layout: tab bar, dark mode, fonts |
| `devices/templates/fishpond.html` | 監測站主畫面：即時狀態、AI 畫面、投餵、批次趨勢、系統設定（含麵包板 LED／RGB／蜂鳴器動畫） | Station main page: live status, AI view, feeding, batch trend and settings (with breadboard LED/RGB/buzzer animation) |
| `devices/tests.py` | 自動測試（27 項）：頁面、API、可信度判斷、投餵、RGB 測試，不需要硬體 | Automated tests (27): pages, APIs, reliability logic, feeding and RGB test, no hardware needed |
| `devices/urls.py` | 網址路由：頁面與各 API 的對應 | URL routing for the page and APIs |
| `devices/views.py` | 網頁與 API：狀態、設定、投餵、LED／RGB 測試、Unity 畫面代理 | Page and APIs: status, settings, feeding, LED/RGB tests and Unity frame proxy |
| `gpio_common.py` | GPIO 腳位共用設定：RGB（共陽極、藍燈 GPIO23）、蜂鳴器 GPIO12 與音符 | Shared GPIO settings: RGB (common anode, blue on GPIO23), buzzer on GPIO12 and tone tables |
| `manage.py` | Django 管理指令入口（啟動網站、資料庫遷移、執行測試） | Django management entry point (run server, migrations, tests) |
| `webmonitor/asgi.py` | ASGI 入口（Django 預設） | ASGI entry point (Django default) |
| `webmonitor/settings.py` | Django 專案設定 | Django project settings |
| `webmonitor/urls.py` | Django 專案網址總表 | Django project URL table |
| `webmonitor/wsgi.py` | WSGI 入口（Django 預設） | WSGI entry point (Django default) |
