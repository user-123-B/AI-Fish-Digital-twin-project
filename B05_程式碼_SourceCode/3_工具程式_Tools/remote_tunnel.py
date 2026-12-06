# ============================================================================
# 檔案 File：remote_tunnel.py
# 中文：遠端觸控展示：用 Cloudflare Tunnel 把本機儀表板開成公開網址並產生 QR Code
# English: Remote touch demo: exposes the local dashboard through a Cloudflare Tunnel and creates a QR code
# 執行／位置 Usage：遠端觸控展示_RemoteDemo.bat
# ============================================================================
"""成果展遠端觸控：以 Cloudflare Tunnel 把本機後端（含儀表板）開成公開 https 網址，並產生 QR Code。
用法：先啟動後端，再執行 python 3_工具程式_Tools/remote_tunnel.py（遠端觸控展示_RemoteDemo.bat 會自動處理）。"""
import re, subprocess, sys, shutil, webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / '7_執行資料_Runtime'
OUT.mkdir(exist_ok=True)

exe = shutil.which('cloudflared') or next((str(p) for p in (ROOT / '3_工具程式_Tools' / 'cloudflared.exe', Path.home() / 'cloudflared.exe') if p.exists()), None)
if not exe:
    print('找不到 cloudflared。請先在命令提示字元執行：winget install --id Cloudflare.cloudflared')
    print('或下載 cloudflared-windows-amd64.exe，改名為 cloudflared.exe 放到 3_工具程式_Tools 資料夾。')
    input('按 Enter 結束'); sys.exit(1)

print('正在建立遠端網址（約 5～15 秒）...')
proc = subprocess.Popen([exe, 'tunnel', '--no-autoupdate', '--url', 'http://localhost:5000'],
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace')
url = None
for line in proc.stdout:
    m = re.search(r'https://[a-z0-9-]+\.trycloudflare\.com', line)
    if m:
        url = m.group(0); break
if not url:
    print('建立失敗，請確認網路連線後重試。'); sys.exit(1)

(OUT / '遠端網址.txt').write_text(url + '\n', encoding='utf-8')
print('\n' + '=' * 56)
print('  遠端觸控網址：' + url)
print('  手機／平板掃 QR Code 或輸入上方網址即可操作儀表板')
print('  此視窗請勿關閉；關閉後網址即失效')
print('=' * 56 + '\n')
try:
    import qrcode
    img = qrcode.make(url); f = OUT / '遠端網址_QR.png'; img.save(f)
    webbrowser.open(f.as_uri())
    print('QR Code 已存為 7_執行資料_Runtime\\遠端網址_QR.png')
except ImportError:
    print('（未安裝 qrcode 套件：執行 pip install qrcode[pil] 後即可自動產生 QR Code）')
for line in proc.stdout:      # 持續轉送 cloudflared 訊息，保持通道開啟
    if 'ERR' in line:
        print(line.rstrip())
proc.wait()
