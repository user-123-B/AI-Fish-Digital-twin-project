# ============================================================================
# 檔案 File：tests.py
# 中文：自動測試（27 項）：頁面、API、可信度判斷、投餵、RGB 測試，不需要硬體
# English: Automated tests (27): pages, APIs, reliability logic, feeding and RGB test, no hardware needed
# 執行／位置 Usage：python manage.py test devices
# ============================================================================
"""魚池現場監測站測試：頁面、LED／模式 API、背景監控、可信度判斷、投餵、Unity 畫面代理。

執行：python manage.py test devices（不需要樹莓派硬體；GPIO、後端都以 mock 取代）
"""

import json
from unittest import mock

from django.test import TestCase


def fake_backend(n=40, mean_len=25.0, batch_id=101, running=False, name='中型魚批'):
    """模擬專題後端 /api/batch/results 的回傳內容（只含監測站會用到的欄位）。"""
    done = {'id': batch_id, 'run_id': '1107_150000', 'name': name, 'rep': 2, 'status': 'done', 'n_fish': 40,
            'n_samples': n, 'n_samples_raw': n * 5, 'ended': 1793600000.0, 'hist_bins': [12, 14, 16],
            'est': {'mean_len': mean_len, 'mean_wt': 300.0, 'total_kg': 12.0, 'hist': [40.0, 60.0]},
            'true': {'mean_len': 25.2, 'hist': [45.0, 55.0]},
            'detect': {'recall_pct': 30.5, 'precision_pct': 81.0}}
    run = dict(done, id=batch_id + 1, status='running', n_samples=8, est=None) if running else None
    return {'batches': [done] + ([run] if run else []), 'running': run}


class PageTests(TestCase):
    """主畫面能顯示（含 Unity 畫面與 LED 測試按鈕）。"""

    def test_page(self):
        with mock.patch('devices.monitor.ensure_started'):
            r = self.client.get('/')
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        for text in ('魚池現場監測站', 'Unity 虛擬魚池', 'led-test'):
            self.assertIn(text, html)


class LedAndModeTests(TestCase):
    """LED 只接受 POST、自動模式拒絕手動按鈕、同時只執行一個動作。"""

    def setUp(self):
        from devices.models import MonitorConfig
        c = MonitorConfig.load()
        c.mode = MonitorConfig.MODE_MANUAL
        c.save()

    def test_get_not_allowed(self):
        self.assertEqual(self.client.get('/control8leds/1').status_code, 405)

    def test_invalid_led_command(self):
        self.assertEqual(self.client.post('/control8leds/99').status_code, 400)

    def test_led_command_and_busy(self):
        with mock.patch('devices.leds.threading.Thread') as t:
            self.assertEqual(self.client.post('/control8leds/1').json()['message'], '奇數LED燈正在閃爍!')
            self.assertIn('執行中', self.client.post('/control8leds/5').json()['message'])
            t.assert_called_once()
        from devices import leds
        d = self.client.get('/api/hw').json()                              # 畫面同步用：LED 正在動作
        self.assertTrue(d['led']['busy'])
        self.assertEqual(d['led']['cmd'], '1')
        self.assertGreaterEqual(d['led']['elapsed_ms'], 0)
        self.assertFalse(d['feeder']['busy'])
        leds._lock.release()

    def test_auto_mode_blocks_manual_led(self):
        from devices.models import EventLog, MonitorConfig
        self.assertTrue(self.client.post('/api/mode/auto').json()['ok'])
        self.assertEqual(MonitorConfig.load().mode, 'auto')
        self.assertIn('自動模式中', self.client.post('/control8leds/1').json()['message'])
        self.assertIn('切換為自動模式', EventLog.objects.first().message)
        self.assertEqual(self.client.post('/api/mode/xyz').status_code, 400)

class MonitorTests(TestCase):
    """背景監控一次：讀後端 → 自動模式亮燈；手動模式不亮燈。"""

    def setUp(self):
        from devices import fishpond, monitor
        fishpond.reset()
        monitor._last_code = None

    def test_check_once_auto_led(self):
        from devices import monitor
        with mock.patch('devices.fishpond.fetch', return_value=fake_backend()), \
                mock.patch('devices.leds.run') as led:
            self.assertEqual(monitor.check_once(), 'trusted')
        led.assert_called_once_with('5', 'beep', source='自動')   # 預設自動模式：綠燈＋蜂鳴器

    def test_beep_only_when_state_changes(self):
        """蜂鳴器只在狀態改變時響；同一狀態再次亮燈不響；LED 忙碌沒亮成功時下次仍會響。"""
        from devices import monitor
        with mock.patch('devices.leds.run', return_value=(True, 'ok')) as led:
            monitor.run_fish_led('trusted')
            monitor.run_fish_led('trusted')
            monitor.run_fish_led('abnormal')
        self.assertEqual([c.args for c in led.call_args_list], [('5', 'beep'), ('5',), ('7', 'beep')])
        with mock.patch('devices.leds.run', return_value=(False, '執行中')) as led:
            monitor.run_fish_led('waiting')
            monitor.run_fish_led('waiting')
        self.assertEqual([c.args for c in led.call_args_list], [('8', 'beep'), ('8', 'beep')])

    def test_manual_mode_no_led(self):
        from devices import monitor
        from devices.models import MonitorConfig
        c = MonitorConfig.load()
        c.mode = 'manual'
        c.save()
        with mock.patch('devices.fishpond.fetch', return_value=fake_backend(n=5)), \
                mock.patch('devices.leds.run') as led:
            self.assertEqual(monitor.check_once(), 'insufficient')
        led.assert_not_called()
        self.assertIn('items', self.client.get('/api/events').json())


class FishpondLogicTests(TestCase):
    """驗證可信度判斷、投餵量計算與「只有可信才自動投餵」。"""

    def setUp(self):
        from devices import fishpond
        from devices.models import MonitorConfig
        fishpond.reset()
        self.config = MonitorConfig.load()      # 預設：自動模式、可信樣本 30、體長 13~40 cm、投餵率 2%、每轉 5 g、最多 10 轉

    def test_evaluate(self):
        """依合格樣本數與平均體長判斷：可信 / 樣本不足 / 體型異常 / 量測中 / 等待資料。"""
        from devices.fishpond import evaluate
        self.assertEqual(evaluate(fake_backend(n=30), self.config)[0], 'trusted')      # 剛好等於門檻視為可信
        self.assertEqual(evaluate(fake_backend(n=29), self.config)[0], 'insufficient')
        self.assertEqual(evaluate(fake_backend(mean_len=12.0), self.config)[0], 'abnormal')
        self.assertEqual(evaluate(fake_backend(mean_len=41.0), self.config)[0], 'abnormal')
        code, latest, running = evaluate(fake_backend(running=True), self.config)
        self.assertEqual(code, 'measuring')
        self.assertEqual(latest['code'], 'trusted')          # 上一批仍可查看
        self.assertEqual(evaluate({'batches': [], 'running': None}, self.config)[0], 'waiting')

    def test_feed_plan(self):
        """投餵量 = 估計總重 × 投餵率。平均體重 300 g 查 FAO 表（>250 g）→ 1.75%：12 kg × 1.75% = 210 g。"""
        from devices.fishpond import feed_plan, summarize, table_rate
        self.assertEqual(table_rate(80), (3.5, '20–100 g'))
        self.assertEqual(table_rate(200)[0], 2.5)
        self.assertEqual(table_rate(600)[0], 1.75)
        s = summarize(fake_backend()['batches'][0])
        p = feed_plan(s, self.config)
        self.assertEqual((p['grams'], p['turns'], p['rate']), (210.0, 10, 1.75))       # 42 轉 → 上限 10
        self.assertEqual((p['dispensed'], p['capped']), (50.0, True))                  # 實際只投 10 × 5 g
        self.assertIn('FAO', p['basis'])
        self.config.grams_per_turn = 60
        p = feed_plan(s, self.config)
        self.assertEqual((p['turns'], p['dispensed'], p['capped']), (4, 240.0, False))  # 210 ÷ 60 = 3.5 → 4
        self.config.feed_table = False                                                # 改用固定投餵率 2%
        self.assertEqual(feed_plan(s, self.config)['grams'], 240.0)
        self.assertIsNone(feed_plan(dict(s, total_kg=None), self.config))

    def test_auto_feed_only_when_trusted(self):
        """啟動時既有批次不補投餵；新批次可信才投餵，不可信只記錄原因。"""
        from devices import fishpond
        from devices.models import BatchRecord, FeedLog
        self.config.mode = 'auto'
        self.config.save()
        with mock.patch('devices.feeder.run', return_value=(True, 'ok')) as feed:
            with mock.patch('devices.fishpond.fetch', return_value=fake_backend(batch_id=1)):
                fishpond.check_once(self.config)                     # 第一次：既有批次只記錄
            feed.assert_not_called()
            with mock.patch('devices.fishpond.fetch', return_value=fake_backend(batch_id=2, n=10)):
                fishpond.check_once(self.config)                     # 新批次但樣本不足 → 不投餵
            feed.assert_not_called()
            with mock.patch('devices.fishpond.fetch', return_value=fake_backend(batch_id=3, n=50)):
                fishpond.check_once(self.config)                     # 新批次且可信 → 投餵
            feed.assert_called_once()
            self.assertEqual(feed.call_args.args, (10,))
            self.assertEqual(feed.call_args.kwargs['mode'], 'serial')           # 預設由 Arduino 控制
            with mock.patch('devices.fishpond.fetch', return_value=fake_backend(batch_id=3, n=50)):
                fishpond.check_once(self.config)                     # 同一批不重複投餵
            feed.assert_called_once()
        self.assertEqual(BatchRecord.objects.count(), 3)
        logs = list(FeedLog.objects.order_by('created_at'))
        self.assertEqual([f.executed for f in logs], [False, True])
        self.assertIn('樣本不足', logs[0].reason)

    def test_manual_mode_does_not_auto_feed(self):
        """手動模式時新批次可信也不自動投餵。"""
        from devices import fishpond
        self.config.mode = 'manual'
        self.config.save()
        with mock.patch('devices.feeder.run') as feed:
            with mock.patch('devices.fishpond.fetch', return_value=fake_backend(batch_id=1)):
                fishpond.check_once(self.config)
            with mock.patch('devices.fishpond.fetch', return_value=fake_backend(batch_id=2)):
                fishpond.check_once(self.config)
            feed.assert_not_called()

    def test_backend_unreachable(self):
        """讀不到後端時視為「等待量測資料」（無連線異常燈號），錯誤原因保留在狀態中。"""
        from urllib.error import URLError
        from devices import fishpond
        from devices.models import EventLog
        with mock.patch('devices.fishpond.fetch', side_effect=URLError('refused')):
            self.assertEqual(fishpond.check_once(self.config), 'waiting')
        st = fishpond.latest_state()
        self.assertEqual(st['status']['label'], '等待量測資料')
        self.assertIn('refused', st['error'])
        self.assertIn('等待量測資料', EventLog.objects.first().message)


class FishpondApiTests(TestCase):
    """驗證監測站 API：狀態、設定檢查、手動與依結果投餵、歷史。"""

    def setUp(self):
        from devices import fishpond
        fishpond.reset()
        with mock.patch('devices.fishpond.fetch', return_value=fake_backend()):
            from devices.models import MonitorConfig
            fishpond.check_once(MonitorConfig.load())

    def post_json(self, url, data):
        return self.client.post(url, json.dumps(data), content_type='application/json')

    def test_status(self):
        with mock.patch('devices.monitor.ensure_started'):
            d = self.client.get('/api/fish/status').json()
        self.assertEqual(d['status']['code'], 'trusted')
        self.assertEqual(d['latest']['mean_len'], 25.0)
        self.assertEqual((d['feed_plan']['grams'], d['feed_plan']['turns']), (210.0, 10))
        for key in ('config', 'led', 'last_feed', 'monitor_running'):
            self.assertIn(key, d)

    def test_config(self):
        from devices.models import MonitorConfig
        r = self.post_json('/api/fish/config', {'backend_url': 'http://192.168.50.10:5000/', 'min_samples': 50,
                                                'len_low': 15, 'len_high': 35, 'feed_rate': 3, 'grams_per_turn': 10,
                                                'max_turns': 5, 'auto_feed': False, 'feed_table': False})
        self.assertEqual(r.status_code, 200)
        c = MonitorConfig.load()
        self.assertEqual((c.backend_url, c.min_samples, c.max_turns, c.auto_feed, c.feed_table),
                         ('http://192.168.50.10:5000', 50, 5, False, False))
        for bad in ({'backend_url': '192.168.50.10'}, {'min_samples': 1}, {'len_low': 30, 'len_high': 20},
                    {'feed_rate': 'abc'}, {'max_turns': 50}, {'feeder_mode': 'usb'}, {'serial_port': 'COM3'}):
            self.assertEqual(self.post_json('/api/fish/config', bad).status_code, 400, bad)

    def test_feed(self):
        from devices.models import FeedLog
        with mock.patch('devices.feeder.run', return_value=(True, '投餵器轉動 2 次')) as feed:
            r = self.post_json('/api/fish/feed', {'turns': 2})
            self.assertTrue(r.json()['ok'])
            self.assertEqual(feed.call_args.args, (2,))
            r = self.post_json('/api/fish/feed', {'plan': True})          # 最新一批可信 → 依計畫投餵 10 轉
            self.assertTrue(r.json()['ok'])
            self.assertEqual(feed.call_args.args, (10,))
        self.assertEqual(self.post_json('/api/fish/feed', {'turns': 99}).status_code, 400)
        self.assertEqual(FeedLog.objects.filter(executed=True).count(), 2)

    def test_feed_plan_refused_when_not_trusted(self):
        from devices import fishpond
        from devices.models import MonitorConfig
        with mock.patch('devices.fishpond.fetch', return_value=fake_backend(n=5)):
            fishpond.check_once(MonitorConfig.load())
        with mock.patch('devices.feeder.run') as feed:
            r = self.post_json('/api/fish/feed', {'plan': True})
            feed.assert_not_called()
        self.assertFalse(r.json()['ok'])
        self.assertIn('樣本不足', r.json()['message'])

    def test_history(self):
        d = self.client.get('/api/fish/history').json()
        self.assertEqual(d['batches'][0]['mean_len'], 25.0)
        self.assertEqual(d['batches'][0]['status'], '估測可信')


class UnityFrameApiTests(TestCase):
    """Unity 虛擬魚池畫面代理。"""

    def test_frame_meta_and_image(self):
        import time as _t
        meta = {'id': 7, 'timestamp': _t.time(), 'url': '/sim-img/frame_07.jpg?v=7', 'img_w': 640, 'img_h': 360,
                'source': 'unity', 'detections': [{'bbox': [1, 2, 30, 20], 'species': 'black', 'conf': 0.9, 'length_cm': 25.3}]}
        with mock.patch('devices.fishpond.fetch_path', return_value=meta):
            d = self.client.get('/api/fish/frame').json()
        self.assertEqual(d['status'], 'ok')
        self.assertEqual(d['img'], '/api/fish/frame.jpg?f=frame_07.jpg&v=7')
        self.assertEqual(d['detections'][0]['length_cm'], 25.3)
        self.assertTrue(d['live'])                                                   # 剛送來的 Unity 畫面＝即時
        for stale in ({'timestamp': _t.time() - 3600}, {'source': 'mock'}):          # 一小時前的畫面、模擬餵送器 → 非即時
            with mock.patch('devices.fishpond.fetch_path', return_value={**meta, **stale}):
                self.assertFalse(self.client.get('/api/fish/frame').json()['live'])
        with mock.patch('devices.fishpond.fetch_path', return_value=b'JPEGDATA'):
            r = self.client.get('/api/fish/frame.jpg?f=frame_07.jpg')
        self.assertEqual((r.status_code, r['Content-Type'], r.content), (200, 'image/jpeg', b'JPEGDATA'))
        self.assertEqual(self.client.get('/api/fish/frame.jpg?f=../../etc/passwd').status_code, 404)

    def test_frame_offline_and_no_data(self):
        from urllib.error import URLError
        with mock.patch('devices.fishpond.fetch_path', side_effect=URLError('x')):
            self.assertEqual(self.client.get('/api/fish/frame').json()['status'], 'offline')
        with mock.patch('devices.fishpond.fetch_path', return_value={'status': 'no_data'}):
            self.assertEqual(self.client.get('/api/fish/frame').json()['status'], 'no_data')


class ArduinoFeederTests(TestCase):
    """樹莓派 ↔ Arduino 投餵器：序列埠協定（FEED n → ACK n、DONE n）與回報寫回投餵紀錄。"""

    FAKE_SERIAL = """
import os
class Serial:
    def __init__(self, port, baud, timeout=None):
        if os.environ.get('FAKE_FAIL_OPEN'):
            raise OSError('could not open port ' + port)
        self.lines, self.sent = [], b''
    def __enter__(self): return self
    def __exit__(self, *a): pass
    def reset_input_buffer(self): pass
    def write(self, data):
        self.sent += data
        n = data.decode().split()[1]
        reply = os.environ.get('FAKE_REPLY', 'ok')
        if reply == 'ok': self.lines = ['ACK ' + n, 'DONE ' + n]
        elif reply == 'err': self.lines = ['ERR turns must be 1-20']
        elif reply == 'ack_only': self.lines = ['ACK ' + n]
    def readline(self):
        return (self.lines.pop(0) + '\\r\\n').encode() if self.lines else b''
"""

    def run_feeder(self, *args, **env):
        """以假的 pyserial 執行 control-feeder.py（不需要 Arduino）。"""
        import os
        import subprocess
        import sys
        import tempfile
        from django.conf import settings
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'serial.py'), 'w') as f:
                f.write(self.FAKE_SERIAL)
            r = subprocess.run([sys.executable, str(settings.BASE_DIR / 'control-feeder.py'), *args],
                               env={**os.environ, 'PYTHONPATH': d, **env}, capture_output=True, text=True, timeout=30)
        return r.returncode, json.loads(r.stdout.strip().splitlines()[-1])

    def test_serial_done(self):
        code, out = self.run_feeder('3')
        self.assertEqual(code, 0)
        self.assertTrue(out['ok'])
        self.assertIn('Arduino 回報完成', out['message'])

    def test_serial_errors(self):
        self.assertEqual(self.run_feeder('3', FAKE_REPLY='err')[1]['ok'], False)
        self.assertIn('沒有回報完成', self.run_feeder('1', FAKE_REPLY='ack_only')[1]['message'])
        self.assertIn('沒有回應', self.run_feeder('1', FAKE_REPLY='none')[1]['message'])
        self.assertIn('無法開啟序列埠', self.run_feeder('1', FAKE_FAIL_OPEN='1')[1]['message'])
        self.assertEqual(self.run_feeder('99')[0], 1)

    def test_worker_writes_confirmation(self):
        from devices import feeder
        from devices.models import EventLog, FeedLog
        for stdout, expect in (('{"ok": true, "message": "Arduino 回報完成：轉動 2 次"}', True),
                               ('{"ok": false, "message": "Arduino 沒有回應"}', False)):
            log = FeedLog.objects.create(source='手動', turns=2)
            done = mock.Mock(stdout=stdout, stderr='', returncode=0 if expect else 2)
            feeder._lock.acquire()
            with mock.patch('devices.feeder.subprocess.run', return_value=done):
                feeder._worker(2, 'serial', '/dev/serial0', log.id)
            log.refresh_from_db()
            self.assertEqual(log.confirmed, expect)
            self.assertFalse(feeder.is_busy())
        self.assertTrue(EventLog.objects.filter(message__contains='投餵未完成').exists())

    def test_hw_state_while_turning(self):
        """投餵器轉動中，/api/hw 回報 busy 與轉動次數（網頁投餵器動畫依此才動）。"""
        from devices import feeder
        with mock.patch('devices.feeder.threading.Thread'), mock.patch('devices.leds.run') as led:
            self.assertTrue(feeder.run(3, mode='serial')[0])
        led.assert_not_called()             # 藍燈與叮咚改由 control-feeder.py 控制，不占用 LED 鎖
        d = self.client.get('/api/hw').json()['feeder']
        self.assertEqual((d['busy'], d['turns'], d['mode']), (True, 3, 'serial'))
        self.assertGreaterEqual(d['elapsed_ms'], 0)
        feeder._lock.release()
        self.assertFalse(self.client.get('/api/hw').json()['feeder']['busy'])


class RgbTestApiTests(TestCase):
    """RGB 藍燈＋叮咚測試：自動模式拒絕、手動模式可執行、/api/hw 回傳 RGB 狀態。"""

    def setUp(self):
        from devices.models import MonitorConfig
        c = MonitorConfig.load()
        c.mode = MonitorConfig.MODE_MANUAL
        c.save()

    def test_auto_mode_refused(self):
        from devices.models import MonitorConfig
        c = MonitorConfig.load(); c.mode = MonitorConfig.MODE_AUTO; c.save()
        r = self.client.post('/api/rgb/test')
        self.assertFalse(r.json()['ok'])

    def test_manual_mode_runs(self):
        with mock.patch('devices.feeder.rgb_test', return_value=(True, 'RGB 藍燈＋叮咚測試中（馬達不轉）')) as m:
            r = self.client.post('/api/rgb/test')
        self.assertTrue(r.json()['ok']); m.assert_called_once()
        self.assertEqual(self.client.get('/api/rgb/test').status_code, 405)

    def test_hw_has_rgb_and_beep(self):
        h = self.client.get('/api/hw').json()
        self.assertIn('rgb', h); self.assertIn('busy', h['rgb']); self.assertIn('beep', h['led'])



class WaterQualityTests(TestCase):
    """驗證水質模擬感測器、判斷規則，以及水質異常時「紅燈、暫停投餵」。"""

    def setUp(self):
        from devices import fishpond, water
        fishpond.reset()
        water.reset()

    def post_json(self, url, data):
        return self.client.post(url, json.dumps(data), content_type='application/json')

    def tick(self, n=1):
        from devices import water
        from devices.models import MonitorConfig
        with mock.patch('devices.water.push'):
            for _ in range(n):
                ev = water.tick(MonitorConfig.load())
        return ev

    def test_evaluate_rules(self):
        from devices.water import evaluate
        ok = {'do_mgl': 6.5, 'ph': 7.5, 'temp_c': 28, 'turbidity_ntu': 20, 'tds_ppm': 400}
        self.assertEqual(evaluate(ok)['status'], 'ok')
        self.assertEqual(evaluate(dict(ok, do_mgl=4.0))['status'], 'warn')
        e = evaluate(dict(ok, do_mgl=2.5))
        self.assertEqual((e['status'], e['stop_feed'], e['feed_factor']), ('danger', True, 0.0))
        self.assertTrue(evaluate(dict(ok, ph=9.3))['stop_feed'])
        e = evaluate(dict(ok, temp_c=19))
        self.assertEqual((e['status'], e['stop_feed'], e['feed_factor']), ('warn', False, 0.5))
        self.assertFalse(evaluate(dict(ok, turbidity_ntu=80))['stop_feed'])

    def test_parse_arduino_line(self):
        from devices.water import parse_wq_line
        self.assertEqual(parse_wq_line('WQ,do=6.2,ph=7.4,t=27.5'), {'do_mgl': 6.2, 'ph': 7.4, 'temp_c': 27.5})
        self.assertIsNone(parse_wq_line('DONE 3'))

    def test_simulator_and_scenario(self):
        from devices.models import WaterReading
        self.assertEqual(self.tick(3)['status'], 'ok')
        self.assertEqual(WaterReading.objects.count(), 3)
        r = self.post_json('/api/water/scenario', {'scenario': 'low_do'})
        self.assertTrue(r.json()['ok'])
        ev = self.tick(12)                                    # 約 2 分鐘後漸變到溶氧 2.2 mg/L
        self.assertEqual(ev['status'], 'danger')
        self.assertLess(WaterReading.objects.first().do_mgl, 3.0)
        self.assertEqual(self.post_json('/api/water/scenario', {'scenario': 'x'}).status_code, 400)
        with mock.patch('devices.monitor.ensure_started'):
            d = self.client.get('/api/water?minutes=30').json()
        self.assertEqual(d['eval']['status'], 'danger')
        self.assertEqual(len(d['history']), 15)
        self.assertEqual(d['scenario'], 'low_do')

    def test_water_alarm_stops_feeding(self):
        """估測可信但溶氧不足 → 狀態「水質異常」、不給投餵計畫、依結果投餵被拒絕。"""
        from devices import fishpond, water
        from devices.models import MonitorConfig
        water.set_scenario('low_do')
        self.tick(12)
        with mock.patch('devices.fishpond.fetch', return_value=fake_backend()):
            code = fishpond.check_once(MonitorConfig.load())
        self.assertEqual(code, 'water')
        with mock.patch('devices.monitor.ensure_started'):
            d = self.client.get('/api/fish/status').json()
        self.assertEqual(d['status']['label'], '水質異常')
        self.assertIsNone(d['feed_plan'])
        with mock.patch('devices.feeder.run') as feed:
            r = self.post_json('/api/fish/feed', {'plan': True})
            feed.assert_not_called()
        self.assertIn('水質異常', r.json()['message'])

    def test_cold_water_halves_feed(self):
        from devices import fishpond, water
        from devices.models import MonitorConfig
        water.set_scenario('cold')
        self.tick(12)
        with mock.patch('devices.fishpond.fetch', return_value=fake_backend()):
            self.assertEqual(fishpond.check_once(MonitorConfig.load()), 'trusted')
        with mock.patch('devices.monitor.ensure_started'):
            d = self.client.get('/api/fish/status').json()
        self.assertEqual(d['feed_plan']['grams'], 105.0)      # 210 g × 0.5
        self.assertIn('水溫', d['feed_plan']['basis'])
