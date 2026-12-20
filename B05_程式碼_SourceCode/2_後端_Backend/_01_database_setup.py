# ============================================================================
# 檔案 File：_01_database_setup.py
# 中文：資料庫建立：定義並建立 SQLite 資料表（體型估測、YOLO 偵測、真實端影像、跨域評估、批次實驗等）
# English: Database setup: defines and creates the SQLite tables (size estimates, YOLO detections, real images, domain gap, batch experiments)
# 執行／位置 Usage：後端啟動時自動呼叫
# ============================================================================
"""
虛擬魚隻體型估測系統 - 資料庫架構

【主題：基於AI影像辨識之虛擬魚隻體型估測與智慧監測系統】
跨域整合：虛擬端（Unity）＋ 真實端（Roboflow 真魚影像）
  fish_size        虛擬端體型估測結果（有 Unity 真值，可算 MAE）
  yolo_detections  YOLOv8 偵測原始結果（虛擬端）
  real_images      真實端影像 + YOLO 偵測框 + Roboflow 標註框（可算 Precision/Recall）
  domain_gap       跨域評估：合成/真實訓練 × 合成/真實測試 的 mAP
  settings         系統設定（預設相機校正、水下增強、姿態校正係數）
  real_calib       真實端相機校正（每個資料來源一組）
  sim_frames       虛擬端畫面 + 偵測框 + 體長體重（Dashboard 虛擬端檢視器）
"""

import sqlite3

from paths import DB_PATH


def init_database():
    """初始化 SQLite 資料庫（若已存在則沿用）"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    # 表1: 體型估測結果（本題核心）
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS fish_size (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp REAL,
        frame_id INTEGER,
        species TEXT,               -- 'black' 或 'white'
        bbox_w_px REAL,             -- 偵測框寬（像素，來自 YOLO 影像辨識）
        bbox_h_px REAL,             -- 偵測框高（像素）
        depth_m REAL,               -- 魚到相機距離（公尺，Unity 引擎提供之先驗）
        length_cm REAL,             -- 估測體長（公分）
        weight_g REAL,              -- 估測體重（公克，W = a·L^b）
        confidence REAL,            -- YOLO 信心度
        length_true_cm REAL,        -- 真實體長（Unity 真值，供誤差驗證；無則 NULL）
        source TEXT                 -- 'sim'(合成)
    )
    """)

    # 表2: YOLOv8 偵測結果
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS yolo_detections (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        frame_id INTEGER,
        timestamp REAL,
        detected_count INTEGER,
        confidence_scores TEXT,
        bounding_boxes TEXT,
        species_predictions TEXT
    )
    """)

    # 表3: 真實端影像（Roboflow 測試集 或 Dashboard 上傳）
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS real_images (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp REAL,
        file TEXT,                  -- real_gallery/ 底下的相對路徑
        img_w INTEGER,
        img_h INTEGER,
        origin TEXT,                -- 'roboflow'(測試集) 或 'upload'(Dashboard 上傳)
        model TEXT,                 -- 偵測用的權重檔名
        detections TEXT,            -- JSON: [{bbox:[x1,y1,x2,y2], conf, cls, name}]
        ground_truth TEXT           -- JSON: [[x1,y1,x2,y2], ...]（Roboflow 標註；上傳圖為空）
    )
    """)

    # 表4: 跨域評估結果（13_real_fish_eval.py 寫入）
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS domain_gap (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp REAL,
        train_domain TEXT,          -- 'sim' 或 'real'（模型用哪邊資料訓練）
        test_domain TEXT,           -- 'sim' 或 'real'（在哪邊資料測試）
        model TEXT,
        precision REAL,
        recall REAL,
        map50 REAL,
        map50_95 REAL,
        n_images INTEGER
    )
    """)

    # 表6: 虛擬端畫面（Unity 07 送來的幀 + YOLO 框 + 引擎深度算出的體長體重；或模擬餵送器的畫面）
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS sim_frames (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp REAL,
        file TEXT,                  -- sim_frames/ 底下的相對路徑
        img_w INTEGER,
        img_h INTEGER,
        source TEXT,                -- 'unity'（07 即時偵測）或 'mock'（12 模擬餵送器）
        detections TEXT,            -- JSON: [{bbox, conf, species, length_cm, weight_g, depth_m, length_true_cm}]
        ground_truth TEXT           -- JSON: Unity 引擎投影框 [{bbox, species, depth_m, length_true_cm}]
    )
    """)

    # 表5: 設定（真實端相機校正）
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY,
        value TEXT
    )
    """)
    cursor.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('real_depth_m', '0.60')")
    cursor.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('real_fov_h', '60')")

    # v2：真實端圖庫裁切到魚身周圍展示 → 記原圖寬度，體長換算的焦距以原圖為準
    cols = [r[1] for r in cursor.execute("PRAGMA table_info(real_images)")]
    if 'src_w' not in cols:
        cursor.execute("ALTER TABLE real_images ADD COLUMN src_w INTEGER")
    if 'source' not in cols:          # 影像來自哪個公開資料集（每個資料集拍攝距離不同 → 各自校正）
        cursor.execute("ALTER TABLE real_images ADD COLUMN source TEXT")
    # 水質：現場監測站每 10 秒一筆（溶氧、pH、水溫、濁度、TDS）；station＝pi 監測站 / backend 後端模擬
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS water_quality (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ts REAL NOT NULL,
        station TEXT,
        do_mgl REAL, ph REAL, temp_c REAL, turbidity_ntu REAL, tds_ppm REAL,
        source TEXT,
        status TEXT
    )""")
    # 真實端相機校正：每個資料來源一組（深度、FOV、校正方法）
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS real_calib (
        source TEXT PRIMARY KEY,
        depth_m REAL NOT NULL,
        fov_h REAL NOT NULL,
        method TEXT,
        note TEXT,
        updated REAL
    )""")
    # 各資料來源的預設相機校正（族群參考校正結果；已有的不覆蓋，新安裝的系統上傳展示照片也量得準）
    #   上傳照片檔名含來源代號（例如 tesis__xxx.jpg）時，後端 upload_source() 會套用這裡的對應校正
    for src, dep, method, note in [
            ('tesis', 1.625, 'auto_ref', '族群參考校正：中位體長對齊 26.0 cm'),
            ('redpond', 0.4264, 'auto_ref', '族群參考校正：中位體長對齊 26.0 cm'),
            ('tank52', 0.79, 'manual', '手動設定機位'),
            ('ijui', 0.4899, 'auto_ref', '族群參考校正：中位體長對齊 26.0 cm（全資料集）'),
            ('tankclose', 0.2141, 'auto_ref', '族群參考校正：中位體長對齊 26.0 cm（全資料集）')]:
        cursor.execute("INSERT OR IGNORE INTO real_calib (source, depth_m, fov_h, method, note, updated) "
                       "VALUES (?, ?, 60.0, ?, ?, 0)", (src, dep, method, note))
    conn.commit()
    conn.close()
    print(f"[OK] Database initialized: {DB_PATH}")


if __name__ == "__main__":
    init_database()
