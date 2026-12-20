# ============================================================================
# 檔案 File：public_tunnel.py
# 中文：公開網址共用模組：把區網服務（儀表板 5000／監測站 8000）開成公開 https 網址，確認連得到才回傳
# English: Shared public-tunnel helper: exposes a local/LAN service as a public https URL and verifies it end-to-end
# 執行／位置 Usage：由 remote_tunnel.py、station_qr.py 匯入；單獨測試：python public_tunnel.py http://localhost:5000
# ============================================================================
"""依序嘗試 Cloudflare Quick Tunnel → localhost.run，每種都實際送一次 GET 驗證，
確定外網連得到才回傳網址；全部失敗回傳 None（呼叫端改用區網網址）。紀錄寫在 7_執行資料_Runtime/通道紀錄_tunnel_log.txt。"""
import json, queue, re, shutil, socket, ssl, subprocess, sys, threading, time, urllib.request
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / '7_執行資料_Runtime'
OUT.mkdir(exist_ok=True)
LOG = OUT / '通道紀錄_tunnel_log.txt'
PROCS = []


def log(msg, show=True):
    line = time.strftime('%H:%M:%S ') + str(msg)
    with open(LOG, 'a', encoding='utf-8') as f:
        f.write(line + '\n')
    if show:
        print('  ' + str(msg), flush=True)


def doh_a(host):
    """用 DNS-over-HTTPS 查網域（不經本機／熱點 DNS，避免「查無此網域」被快取在熱點上）"""
    for url in (f'https://1.1.1.1/dns-query?name={host}&type=A', f'https://dns.google/resolve?name={host}&type=A'):
        try:
            req = urllib.request.Request(url, headers={'accept': 'application/dns-json'})
            ans = json.load(urllib.request.urlopen(req, timeout=8)).get('Answer', [])
            ips = [a['data'] for a in ans if a.get('type') == 1]
            if ips:
                return ips
        except Exception as e:
            log(f'DoH {url.split("/")[2]} 失敗：{e}', False)
    return []


def probe(host, path, ip=None, scheme='https', port=None, timeout=10):
    """實際送 GET，回傳 HTTP 狀態碼（字串）；失敗回傳空字串"""
    port = port or (443 if scheme == 'https' else 80)
    try:
        raw = socket.create_connection((ip or host, port), timeout=timeout)
        s = ssl.create_default_context().wrap_socket(raw, server_hostname=host) if scheme == 'https' else raw
        s.settimeout(timeout)
        s.sendall(f'GET {path} HTTP/1.1\r\nHost: {host}\r\nUser-Agent: Mozilla/5.0 aifish-check\r\n'
                  f'Accept: */*\r\nConnection: close\r\n\r\n'.encode())
        data = s.recv(256)
        s.close()
        code = data.split(b' ')[1].decode() if data.startswith(b'HTTP/') else ''
        if code != '200':
            log(f'驗證 {host}{path} → {data[:80]!r}', False)
        return code
    except Exception as e:
        log(f'驗證 {host}{path} 例外：{e}', False)
        return ''


def _start(cmd, pattern):
    log('執行：' + ' '.join(cmd), False)
    try:
        p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding='utf-8', errors='replace',
                             creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except Exception as e:
        log(f'無法啟動：{e}')
        return None, None
    PROCS.append(p)
    q = queue.Queue()

    def reader():
        for line in p.stdout:
            line = line.rstrip()
            if line and '\x1b[' not in line:
                log(line, False)
            m = re.search(pattern, line)
            q.put(('url', m.group(0)) if m else ('line', line))
        q.put(('exit', None))
    threading.Thread(target=reader, daemon=True).start()
    return p, q


def _wait_url(q, secs):
    end = time.time() + secs
    while time.time() < end:
        try:
            kind, val = q.get(timeout=1)
        except queue.Empty:
            continue
        if kind == 'url':
            return val
        if kind == 'exit':
            return None
    return None


def stop(p):
    try:
        p.terminate()
    except Exception:
        pass


def stop_all():
    for p in PROCS:
        stop(p)


def cloudflared_exe():
    return shutil.which('cloudflared') or next((str(p) for p in (
        ROOT / '3_工具程式_Tools' / 'cloudflared.exe', Path.home() / 'cloudflared.exe',
        Path(r'C:\Program Files (x86)\cloudflared\cloudflared.exe'),
        Path(r'C:\Program Files\cloudflared\cloudflared.exe')) if p.exists()), None)


def try_cloudflare(target, path, label):
    exe = cloudflared_exe()
    if not exe:
        log(f'[{label}] 找不到 cloudflared，略過 Cloudflare')
        return None
    for attempt in (1, 2):
        log(f'[{label}] Cloudflare 第 {attempt} 次建立 ...')
        p, q = _start([exe, 'tunnel', '--no-autoupdate', '--url', target], r'https://[a-z0-9-]+\.trycloudflare\.com')
        if not p:
            return None
        url = _wait_url(q, 40)
        if url:
            host = url.split('//')[1]
            log(f'[{label}] 取得 {url}，驗證中（最多 60 秒）...')
            end = time.time() + 60
            while time.time() < end:
                ips = doh_a(host)
                if ips and probe(host, path, ips[0]) == '200':
                    return url, p, q
                time.sleep(5)
            log(f'[{label}] Cloudflare 網址連不到（Cloudflare 端沒有生效）')
        stop(p)
    return None


def try_localhost_run(target, path, label):
    if not shutil.which('ssh'):
        log(f'[{label}] 找不到 ssh，略過 localhost.run')
        return None
    u = urlparse(target)
    log(f'[{label}] localhost.run 建立 ...')
    p, q = _start(['ssh', '-T', '-o', 'StrictHostKeyChecking=accept-new', '-o', 'ServerAliveInterval=30',
                   '-o', 'ExitOnForwardFailure=yes', '-R', f'80:{u.hostname}:{u.port or 80}', 'nokey@localhost.run'],
                  r'https://[a-z0-9-]+(?:\.app)?\.lhr\.life')
    if not p:
        return None
    url = _wait_url(q, 40)
    if url:
        host = url.split('//')[1]
        log(f'[{label}] 取得 {url}，驗證中 ...')
        end = time.time() + 45
        while time.time() < end:
            if probe(host, path) == '200':
                return url, p, q
            time.sleep(4)
        log(f'[{label}] localhost.run 網址連不到')
    stop(p)
    return None


def open_public(target, path='/', label='服務'):
    """target 例：http://localhost:5000、http://192.168.43.12:8000；path 為驗證用路徑。
    成功回傳 (公開網址, 程序, 輸出佇列)，失敗回傳 None。"""
    return try_cloudflare(target, path, label) or try_localhost_run(target, path, label)


if __name__ == '__main__':       # 單獨測試
    t = sys.argv[1] if len(sys.argv) > 1 else 'http://localhost:5000'
    pth = sys.argv[2] if len(sys.argv) > 2 else '/health'
    r = open_public(t, pth, '測試')
    print('結果：', r[0] if r else '失敗')
    stop_all()
