# ============================================================================
# 檔案 File：models.py
# 中文：監測站資料模型：設定、每批結果、投餵紀錄、事件紀錄、水質讀值
# English: Station data models: settings, batch records, feed log, event log and water-quality readings
# 執行／位置 Usage：Django ORM
# ============================================================================
"""魚池現場監測站的資料模型（SQLite：db.sqlite3）。

  MonitorConfig ：監測站設定（只有一筆）——專題後端網址、可信度門檻、投餵參數、自動/手動模式
  BatchRecord   ：每一批整批體型估測結果（由專題後端 /api/batch/results 讀取）
  FeedLog       ：投餵紀錄（自動／手動；未投餵時記錄原因）
  EventLog      ：系統事件（狀態改變、投餵、設定修改）
  WaterReading  ：水質讀值（溶氧、pH、水溫、濁度、TDS；每 10 秒一筆，保留 7 天）
"""

from django.db import models


class MonitorConfig(models.Model):
    """監測站設定（單例：固定使用 pk=1）。"""

    MODE_AUTO = 'auto'
    MODE_MANUAL = 'manual'
    MODE_CHOICES = [(MODE_AUTO, '自動模式'), (MODE_MANUAL, '手動模式')]
    FEEDER_CHOICES = [('serial', 'Arduino 控制（序列埠，有回報確認）'), ('gpio', '樹莓派 GPIO18 直接控制（備援）')]

    # 自動模式：LED 顯示可信度燈號、新批次可信時自動投餵；手動模式：網頁按鈕控制 LED
    mode = models.CharField('運作模式', max_length=10, choices=MODE_CHOICES, default=MODE_AUTO)
    # 專題後端（電腦上的 03_flask_backend.py）網址；電腦 IP 變了要在網頁上修改
    backend_url = models.CharField('專題後端網址', max_length=200, default='http://10.35.135.55:5000')
    # 估測可信度門檻：合格樣本數達此值才可信（專題報告：30 個以上整批誤差趨於穩定）
    min_samples = models.PositiveIntegerField('可信樣本數下限', default=30)
    # 平均體長正常範圍（cm）：超出代表魚群、鏡頭或校正可能有問題
    len_low = models.FloatField('體長下限(cm)', default=13.0)
    len_high = models.FloatField('體長上限(cm)', default=40.0)
    # 投餵：投餵量 = 估計總重 × 投餵率；伺服馬達轉動次數 = 投餵量 ÷ 每轉投餵量
    #   投餵率預設依估測平均體重查 FAO 吳郭魚投餵表（fishpond.FEED_TABLE）；關掉查表時用固定投餵率
    auto_feed = models.BooleanField('自動投餵', default=True)
    feed_table = models.BooleanField('投餵率依體重查表', default=True)
    feed_rate = models.FloatField('固定投餵率(%)', default=2.0)
    grams_per_turn = models.FloatField('每轉投餵量(g)', default=5.0)
    max_turns = models.PositiveIntegerField('單次最多轉動次數', default=10)
    # 投餵器：預設由 Arduino 控制馬達（樹莓派 UART /dev/serial0 → Arduino D10/D11），轉完回報 DONE
    feeder_mode = models.CharField('投餵器控制', max_length=10, choices=FEEDER_CHOICES, default='serial')
    serial_port = models.CharField('序列埠', max_length=40, default='/dev/serial0')
    updated_at = models.DateTimeField('最後修改時間', auto_now=True)

    @classmethod
    def load(cls):
        """取得唯一的設定；第一次使用時以預設值建立。"""
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def as_dict(self):
        return {
            'mode': self.mode, 'backend_url': self.backend_url, 'min_samples': self.min_samples,
            'len_low': self.len_low, 'len_high': self.len_high, 'auto_feed': self.auto_feed,
            'feed_table': self.feed_table, 'feed_rate': self.feed_rate, 'grams_per_turn': self.grams_per_turn,
            'max_turns': self.max_turns, 'feeder_mode': self.feeder_mode, 'serial_port': self.serial_port,
        }


class BatchRecord(models.Model):
    """一批整批體型估測結果（每批只存一筆）。"""

    batch_id = models.IntegerField('後端批次編號', unique=True)
    run_id = models.CharField('實驗編號', max_length=40, blank=True)
    name = models.CharField('批次名稱', max_length=40, blank=True)
    finished_at = models.DateTimeField('完成時間', null=True, blank=True)
    n_samples = models.IntegerField('合格樣本數', default=0)
    mean_len = models.FloatField('平均體長(cm)', null=True, blank=True)
    mean_wt = models.FloatField('平均體重(g)', null=True, blank=True)
    total_kg = models.FloatField('估計總重(kg)', null=True, blank=True)
    status = models.CharField('可信度狀態', max_length=20)          # trusted / insufficient / abnormal
    created_at = models.DateTimeField('紀錄時間', auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-batch_id']


class FeedLog(models.Model):
    """投餵紀錄。"""

    created_at = models.DateTimeField('時間', auto_now_add=True, db_index=True)
    batch_id = models.IntegerField('依據批次', null=True, blank=True)
    source = models.CharField('來源', max_length=10)                # 自動 / 手動
    grams = models.FloatField('投餵量(g)', default=0)
    turns = models.IntegerField('轉動次數', default=0)
    executed = models.BooleanField('是否下達投餵', default=True)
    confirmed = models.BooleanField('投餵器回報完成', null=True, blank=True)   # None=等待回報、True=已確認、False=失敗
    reason = models.CharField('說明', max_length=200, blank=True)
    note = models.CharField('投餵器回報', max_length=200, blank=True)

    class Meta:
        ordering = ['-created_at']


class EventLog(models.Model):
    """系統事件紀錄。"""

    LEVEL_CHOICES = [('info', '資訊'), ('warning', '警告'), ('danger', '嚴重')]

    created_at = models.DateTimeField('時間', auto_now_add=True, db_index=True)
    level = models.CharField('等級', max_length=10, choices=LEVEL_CHOICES, default='info')
    message = models.CharField('內容', max_length=200)

    class Meta:
        ordering = ['-created_at']


class WaterReading(models.Model):
    """一筆水質讀值（目前來源為模擬感測器 sim；接上實體感測器後為 sensor）。"""

    created_at = models.DateTimeField('時間', auto_now_add=True, db_index=True)
    do_mgl = models.FloatField('溶氧(mg/L)', null=True)
    ph = models.FloatField('pH', null=True)
    temp_c = models.FloatField('水溫(°C)', null=True)
    turbidity_ntu = models.FloatField('濁度(NTU)', null=True)
    tds_ppm = models.FloatField('TDS(ppm)', null=True)
    source = models.CharField('來源', max_length=10, default='sim')        # sim 模擬 / sensor 實體感測器
    status = models.CharField('水質狀態', max_length=10, default='ok')     # ok / warn / danger

    class Meta:
        ordering = ['-created_at']

    def as_dict(self):
        from django.utils import timezone
        return {'time': timezone.localtime(self.created_at).strftime('%m-%d %H:%M:%S'),
                'ts': self.created_at.timestamp(), 'do_mgl': self.do_mgl, 'ph': self.ph, 'temp_c': self.temp_c,
                'turbidity_ntu': self.turbidity_ntu, 'tds_ppm': self.tds_ppm, 'source': self.source, 'status': self.status}
