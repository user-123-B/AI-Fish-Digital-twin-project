# ============================================================================
# 檔案 File：station_qr.py
# 中文：監測站 QR Code：在同一網路自動尋找樹莓派監測站（port 8000），產生給平板／手機掃描的 QR Code
# English: Field-station QR code: finds the Raspberry Pi station (port 8000) on the local network and creates a QR code for tablets/phones
# 執行／位置 Usage：監測站QR_StationQR.bat
# ============================================================================
"""成果展用：產生「現場監測站」網頁的 QR Code，平板／手機掃描即可開啟（取代原本的 7 吋螢幕）。

用法：
  python 3_工具程式_Tools/station_qr.py              自動在同一個網路找樹莓派（找 port 8000 的監測站）
  python 3_工具程式_Tools/station_qr.py 192.168.43.12   直接指定樹莓派 IP
筆電、樹莓派、平板要連同一個網路（建議手機熱點；會場 Wi-Fi 常會隔離裝置）。
產生：7_執行資料_Runtime/監測站_QR.png（若已執行 遠端觸控展示_RemoteDemo.bat，另產生「成果展_QR.png」含儀表板 QR）。
"""
import concurrent.futures as cf
import ipaddress
import json
import socket
import subprocess
import sys
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / '7_執行資料_Runtime'
OUT.mkdir(exist_ok=True)
SAVED = OUT / '監測站IP.txt'
PORT = 8000


def is_station(ip, timeout=0.6):
    """該 IP 的 port 8000 是不是監測站（/api/hw 回傳含 led 與 feeder 的 JSON）。"""
    try:
        with socket.create_connection((ip, PORT), timeout=timeout):
            pass
        with urllib.request.urlopen(f'http://{ip}:{PORT}/api/hw', timeout=2) as r:
            d = json.loads(r.read().decode('utf-8'))
        return 'led' in d and 'feeder' in d
    except Exception:
        return False


def local_networks():
    """本機所有 IPv4 所在的 /24 網段。"""
    ips = set()
    try:
        out = subprocess.run(['ipconfig'], capture_output=True, text=True, errors='ignore').stdout
        for line in out.splitlines():
            if 'IPv4' in line and ':' in line:
                ips.add(line.split(':')[-1].strip())
    except Exception:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.connect(('8.8.8.8', 80)); ips.add(s.getsockname()[0]); s.close()
    except Exception:
        pass
    nets = []
    for ip in ips:
        try:
            a = ipaddress.ip_address(ip)
            if a.is_private and not a.is_loopback and not str(a).startswith('169.254'):
                nets.append(ipaddress.ip_network(f'{ip}/24', strict=False))
        except ValueError:
            pass
    return list(dict.fromkeys(nets))


def find_station():
    # 1. 上次找到的 IP
    if SAVED.exists():
        ip = SAVED.read_text(encoding='utf-8').strip()
        if ip and is_station(ip):
            return ip
    # 2. 樹莓派預設主機名稱
    for name in ('raspberrypi.local', 'raspberrypi'):
        try:
            ip = socket.gethostbyname(name)
            if is_station(ip):
                return ip
        except OSError:
            pass
    # 3. 掃描同一個網段
    for net in local_networks():
        print(f'掃描 {net} ...')
        hosts = [str(h) for h in net.hosts()]
        with cf.ThreadPoolExecutor(max_workers=64) as ex:
            for ip, ok in zip(hosts, ex.map(lambda h: is_station(h, 0.4), hosts)):
                if ok:
                    return ip
    return None


def make_card(items, path):
    """把一或兩個 QR Code 排成一張可列印的卡片。items = [(標題, 網址), ...]"""
    import qrcode
    from PIL import Image, ImageDraw, ImageFont
    font_path = next((p for p in (r'C:\Windows\Fonts\kaiu.ttf', r'C:\Windows\Fonts\msjh.ttc') if Path(p).exists()), None)
    def font(sz):
        return ImageFont.truetype(font_path, sz) if font_path else ImageFont.load_default()
    qs = [qrcode.make(url, box_size=12, border=2).convert('RGB').resize((560, 560)) for _, url in items]
    W = 640 * len(items); H = 820
    card = Image.new('RGB', (W, H), 'white'); d = ImageDraw.Draw(card)
    for k, ((title, url), q) in enumerate(zip(items, qs)):
        x = k * 640
        d.text((x + 320, 50), title, fill='#1F4E79', font=font(44), anchor='mm')
        card.paste(q, (x + 40, 100))
        d.text((x + 320, 700), url, fill='#333333', font=font(26), anchor='mm')
        d.text((x + 320, 750), '平板／手機掃描開啟', fill='#666666', font=font(28), anchor='mm')
    card.save(path)


def main():
    ip = sys.argv[1] if len(sys.argv) > 1 else None
    if ip and not is_station(ip):
        print(f'⚠ {ip}:{PORT} 連不到監測站，仍以此 IP 產生 QR Code（請確認樹莓派已開機、同一個網路）')
    if not ip:
        print('正在尋找樹莓派監測站（port 8000）...')
        ip = find_station()
    if not ip:
        print('找不到監測站。請確認：')
        print('  1. 樹莓派已開機（設定過開機自動啟動，插電約 30 秒）')
        print('  2. 筆電、樹莓派、平板連同一個網路（手機熱點）')
        print('  3. 或在樹莓派執行 hostname -I 查 IP，再執行：python 3_工具程式_Tools/station_qr.py <IP>')
        input('按 Enter 結束'); sys.exit(1)
    SAVED.write_text(ip, encoding='utf-8')
    url = f'http://{ip}:{PORT}/'
    print('\n' + '=' * 52)
    print('  現場監測站網址：' + url)
    print('=' * 52)
    try:
        items = [('現場監測站', url)]
        make_card(items, OUT / '監測站_QR.png')
        out = OUT / '監測站_QR.png'
        remote = OUT / '遠端網址.txt'
        import time
        if remote.exists() and time.time() - remote.stat().st_mtime < 12 * 3600:   # 今天的遠端網址才放
            items = [('AI Fish 儀表板', remote.read_text(encoding='utf-8').strip()), ('現場監測站', url)]
            out = OUT / '成果展_QR.png'
            make_card(items, out)
        webbrowser.open(out.as_uri())
        print(f'QR Code 已存為 7_執行資料_Runtime\\{out.name}')
    except ImportError:
        print('（未安裝 qrcode 套件：執行 pip install qrcode[pil] 後即可產生 QR Code）')
    webbrowser.open(url)


if __name__ == '__main__':
    main()
