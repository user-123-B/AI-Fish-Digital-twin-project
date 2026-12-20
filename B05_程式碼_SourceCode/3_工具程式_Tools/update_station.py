# ============================================================================
# 檔案 File：update_station.py
# 中文：把電腦上改好的監測站程式（devices 資料夾：網頁、水質模組、資料表）複製到樹莓派、更新資料庫並重新啟動
# English: Copies the updated field-station app (devices folder: pages, water-quality module, migrations) to the Raspberry Pi, migrates the database and restarts it
# 執行／位置 Usage：更新監測站_UpdateStation.bat（樹莓派要開機、和筆電連同一個熱點；過程中輸入樹莓派密碼）
# ============================================================================
import subprocess, sys, time, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import station_qr as sq

ROOT = Path(__file__).resolve().parents[1]
DEV = ROOT / '9_現場監測站_FieldStation' / 'esd-fishpond' / 'devices'      # 整個 devices 資料夾一起更新
CSRF = "CSRF_TRUSTED_ORIGINS = ['https://*.trycloudflare.com', 'https://*.lhr.life', 'https://*.localhost.run']"   # 手機用公開網址時按鈕可用
MARK = 'id="water"'                # 新版網頁才有的內容（水質分頁），用來確認更新成功


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    ip = args[0] if args else None
    if not ip:
        print('正在尋找樹莓派監測站（port 8000）...')
        ip = sq.find_station()
    if not ip:
        print('找不到樹莓派。請確認樹莓派已開機、和筆電連同一個熱點，或執行：python 3_工具程式_Tools/update_station.py <樹莓派IP>')
        input('按 Enter 結束'); return
    print(f'找到樹莓派：{ip}')
    user = input('樹莓派使用者名稱（直接按 Enter＝pi）：').strip() or 'pi'
    print('\n接下來請輸入樹莓派密碼（輸入時畫面不會顯示，打完按 Enter）')
    print('\n[1/2] 複製檔案到樹莓派')
    r = subprocess.run(['scp', '-r', '-o', 'StrictHostKeyChecking=accept-new', str(DEV), f'{user}@{ip}:/tmp/'])
    if r.returncode == 0:
        print('\n[2/2] 放到正確位置並重新啟動監測站（再輸入一次樹莓派密碼）')
        cmd = ('rm -rf /tmp/devices/__pycache__ /tmp/devices/migrations/__pycache__ && '
               'cp -r /tmp/devices/. ~/esd-fishpond/devices/ && rm -rf /tmp/devices && '
               f'(grep -q CSRF_TRUSTED_ORIGINS ~/esd-fishpond/webmonitor/settings.py || echo "{CSRF}" >> ~/esd-fishpond/webmonitor/settings.py) && '
               'cd ~/esd-fishpond && PY=.venv/bin/python && { [ -x $PY ] || PY=python3; } && '
               '$PY manage.py migrate --noinput && '
               '{ systemctl cat esd-fishpond >/dev/null 2>&1 && sudo systemctl restart esd-fishpond || '
               '{ pkill -f "manage.py runserver"; sleep 1; setsid nohup $PY manage.py runserver 0.0.0.0:8000 --noreload '
               '>/tmp/station.log 2>&1 < /dev/null & sleep 5; }; }; '
               'curl -s -o /dev/null -w "監測站回應 HTTP %{http_code}\\n" http://127.0.0.1:8000/ || tail -15 /tmp/station.log')
        r = subprocess.run(['ssh', '-t', f'{user}@{ip}', cmd])
        time.sleep(5)
    if r.returncode != 0:
        print('\n✘ 複製失敗：請確認使用者名稱／密碼，以及樹莓派已開啟 SSH（sudo raspi-config → Interface Options → SSH）。')
        input('按 Enter 結束'); return
    time.sleep(1)
    try:
        html = urllib.request.urlopen(f'http://{ip}:8000/', timeout=8).read().decode('utf-8', 'ignore')
        ok = MARK in html
    except Exception as e:
        ok = False
        print('讀取監測站網頁失敗：', e)
    if ok:
        print('\n✔ 監測站網頁已更新並生效。平板重新整理網頁即可。')
    else:
        print('\n已複製，但網頁還沒顯示新版。請在樹莓派執行：sudo systemctl restart esd-fishpond')
    input('按 Enter 結束')


if __name__ == '__main__':
    main()
