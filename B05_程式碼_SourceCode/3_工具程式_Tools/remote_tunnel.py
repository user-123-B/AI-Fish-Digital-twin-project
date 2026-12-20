# ============================================================================
# 檔案 File：remote_tunnel.py
# 中文：遠端觸控展示：把本機儀表板開成公開網址並產生 QR Code（確定外網連得到才給 QR）
# English: Remote touch demo: exposes the local dashboard as a verified public URL and creates a QR code
# 執行／位置 Usage：遠端觸控展示QR_RemoteDemo.bat
#   python 3_工具程式_Tools/remote_tunnel.py          自動：Cloudflare → localhost.run → 區網
#   python 3_工具程式_Tools/remote_tunnel.py --lan    直接用區網網址（來賓需連同一個熱點）
# ============================================================================
import queue, socket, sys, time, webbrowser
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import public_tunnel as pt

OUT = pt.OUT
PORT = 5000


def lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.connect(('8.8.8.8', 80))
        ip = s.getsockname()[0]; s.close(); return ip
    except Exception:
        return socket.gethostbyname(socket.gethostname())


def publish(url, note):
    url = url.rstrip('/') + '/?mode=guest'        # 來賓模式：隱藏批次實驗、上傳、相機校正等操作
    (OUT / '遠端網址.txt').write_text(url + '\n', encoding='utf-8')
    print('\n' + '=' * 62)
    print('  ✔ 已實際連線驗證：' + url)
    print('  ' + note)
    print('  此視窗請勿關閉；關閉後網址即失效')
    print('=' * 62 + '\n', flush=True)
    try:
        import qrcode
        f = OUT / '遠端網址_QR.png'
        qrcode.make(url).save(f)
        webbrowser.open(f.as_uri())
        print('QR Code 已存為 7_執行資料_Runtime\\遠端網址_QR.png（再執行 監測站QR 可合成一張兩個 QR 的卡片）')
    except ImportError:
        print('（未安裝 qrcode 套件：執行 pip install qrcode[pil] 後即可自動產生 QR Code）')


def main():
    pt.log('===== 遠端觸控展示 啟動 =====', False)
    if pt.probe('localhost', '/health', '127.0.0.1', 'http', PORT, 5) != '200':
        print('後端 localhost:5000 沒有回應，請先啟動後端。'); input('按 Enter 結束'); return
    res = None
    if '--lan' not in sys.argv:
        print('正在建立公開網址（會先實際連線驗證，約 10～90 秒）...', flush=True)
        res = pt.open_public(f'http://localhost:{PORT}', '/health', '儀表板')
    if not res:
        url = f'http://{lan_ip()}:{PORT}/'
        print('\n公開網址建立失敗，改用區網網址。')
        publish(url, '區網網址：來賓手機須先連上與筆電相同的 Wi-Fi／手機熱點')
        input('按 Enter 結束（後端會繼續執行）'); return
    url, p, q = res
    publish(url, '公開網址：來賓用自己的 4G／5G 或任何網路都能開')
    last_ok = time.time()
    while p.poll() is None:                    # 監看：網址更換就重產 QR；連不到超過 2 分鐘就提醒
        try:
            kind, val = q.get(timeout=30)
            if kind == 'url' and val != url:
                url = val; print('通道網址已更換，重新產生 QR Code'); publish(url, '（網址已更換，請改用新的 QR Code）')
            continue
        except queue.Empty:
            pass
        if pt.probe(url.split('//')[1], '/health') == '200':
            last_ok = time.time()
        elif time.time() - last_ok > 120:
            print('⚠ 公開網址已超過 2 分鐘連不到，請關閉此視窗並重新執行 遠端觸控展示QR_RemoteDemo.bat', flush=True)
            last_ok = time.time()
    print('通道已中斷，請重新執行 遠端觸控展示QR_RemoteDemo.bat'); input('按 Enter 結束')


if __name__ == '__main__':
    try:
        main()
    finally:
        pt.stop_all()
