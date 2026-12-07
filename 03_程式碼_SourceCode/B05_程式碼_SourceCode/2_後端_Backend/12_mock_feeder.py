# ============================================================================
# 檔案 File：12_mock_feeder.py
# 中文：模擬資料餵送器：沒有 Unity 時，產生模擬魚群畫面與偵測資料送給後端，讓儀表板照常有數據（展示備案）
# English: Mock data feeder: generates simulated fish frames and detections for the backend when Unity is not running (demo fallback)
# 執行／位置 Usage：先啟動後端，再執行 python 2_後端_Backend/12_mock_feeder.py（或 模擬展示_SimDemo.bat）
# ============================================================================
"""
模擬資料餵送器 — 沒有 Unity 也能讓系統完整運作（Demo 備案）

每隔幾秒做兩件事：
  1. 模擬一批「相機拍到魚 → 偵測框 → 引擎深度 + 真值」送 /api/size-estimate
     （和 Unity 11_SizeEstimator 格式相同 → 總覽 / 體型分析 / 日誌有數據）
  2. 畫一張水下魚群畫面（黑魚、紅魚，大小依針孔相機由真實體長與深度算出），
     連同框與深度送 /api/sim-frame → Dashboard「跨域對照」虛擬端畫面顯示
     名字、體長、體重、信心度與偵測框

用法：先啟動後端（python 03_flask_backend.py），再開新視窗：
      python 12_mock_feeder.py
  Ctrl+C 停止。
"""

import base64
import json
import math
import random
import time
import urllib.request

import cv2
import numpy as np

BACKEND = "http://localhost:5000"
IMAGE_W, IMAGE_H = 640, 400
FOV_H = 75.0                 # 與 Unity 相機一致的水平 FOV
INTERVAL = 2.0               # 每幾秒送一批
COLORS = {'black': (52, 52, 46), 'white': (70, 90, 225)}   # BGR：黑魚深灰、紅魚橘紅


def focal_px(img_w, fov_deg):
    return img_w / (2.0 * math.tan(math.radians(fov_deg) / 2.0))


def bbox_w_from_truth(length_cm, depth_m):
    """真實體長 + 深度 → 應有的框寬(px)（針孔相機），再加 ±3% 模擬偵測誤差"""
    return (length_cm / 100.0) * focal_px(IMAGE_W, FOV_H) / depth_m * (1 + random.uniform(-0.03, 0.03))


def make_fish(n):
    fish = []
    for _ in range(n):
        sp = random.choice(['black', 'white'])
        # 同批養殖魚體長近似常態：黑（尼羅）平均 27 cm、紅（雜交種）平均 25 cm，CV 約 10%，限制在正常範圍內
        mu = 27.0 if sp == 'black' else 25.0
        true_len = min(34.0, max(18.0, random.gauss(mu, mu * 0.10)))
        depth = random.uniform(1.2, 2.6)
        bw = bbox_w_from_truth(true_len, depth)
        fish.append({'species': sp, 'true_len': true_len, 'depth': depth, 'bw': bw, 'bh': bw * 0.42})
    return fish


def draw_frame(fish):
    """水下背景 + 光柱 + 氣泡 + 魚（遠的先畫），回傳影像與每尾的框"""
    y = np.linspace(0, 1, IMAGE_H)[:, None]
    img = np.zeros((IMAGE_H, IMAGE_W, 3), np.float32)
    img[..., 0] = 150 - 70 * y          # B
    img[..., 1] = 120 - 60 * y          # G
    img[..., 2] = 40 - 25 * y           # R
    for _ in range(4):                  # 光柱
        x0 = random.randint(0, IMAGE_W)
        pts = np.array([[x0, 0], [x0 + 40, 0], [x0 + 140, IMAGE_H], [x0 + 60, IMAGE_H]], np.int32)
        ov = img.copy(); cv2.fillPoly(ov, [pts], (200, 200, 140))
        img = cv2.addWeighted(ov, 0.07, img, 0.93, 0)
    img = np.clip(img + np.random.normal(0, 4, img.shape), 0, 255).astype(np.uint8)
    for _ in range(25):                 # 氣泡
        cv2.circle(img, (random.randint(0, IMAGE_W), random.randint(0, IMAGE_H)), random.randint(1, 3),
                   (230, 230, 210), 1, cv2.LINE_AA)

    boxes, taken = [], []
    for f in sorted(fish, key=lambda f: -f['depth']):
        bw, bh = f['bw'], f['bh']
        for _ in range(60):                     # 找一個不和其他魚（含標籤空間）重疊的位置
            cx = random.uniform(bw / 2 + 4, IMAGE_W - bw / 2 - 4)
            cy = random.uniform(bh / 2 + 24, IMAGE_H - bh / 2 - 4)
            r = (cx - bw / 2, cy - bh / 2 - 22, cx + bw / 2, cy + bh / 2)
            if not any(r[0] < t[2] and t[0] < r[2] and r[1] < t[3] and t[1] < r[3] for t in taken):
                break
        taken.append(r)
        face_left = random.random() < 0.5
        col = COLORS[f['species']]
        body_w = bw * 0.80
        bx = cx - bw * 0.10 if face_left else cx + bw * 0.10     # 身體偏向頭部那側，另一側留給尾巴
        cv2.ellipse(img, (int(bx), int(cy)), (int(body_w / 2), int(bh / 2)), 0, 0, 360, col, -1, cv2.LINE_AA)
        tail_x = cx + bw / 2 if face_left else cx - bw / 2
        root_x = bx + body_w / 2 - 2 if face_left else bx - body_w / 2 + 2
        tail = np.array([[root_x, cy], [tail_x, cy - bh / 2], [tail_x, cy + bh / 2]], np.int32)
        cv2.fillPoly(img, [tail], col, cv2.LINE_AA)
        eye_x = bx - body_w * 0.32 if face_left else bx + body_w * 0.32
        cv2.circle(img, (int(eye_x), int(cy - bh * 0.1)), max(2, int(bh * 0.08)), (240, 240, 240), -1, cv2.LINE_AA)
        x1, y1, x2, y2 = cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2
        boxes.append({'species': f['species'], 'bbox': [round(x1, 1), round(y1, 1), round(x2, 1), round(y2, 1)],
                      'conf': round(random.uniform(0.82, 0.97), 3),
                      'depth_m': round(f['depth'], 3), 'length_true_cm': round(f['true_len'], 2)})
    return img, boxes


def post(path, payload):
    req = urllib.request.Request(BACKEND + path, data=json.dumps(payload).encode('utf-8'),
                                 headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=8) as resp:
        return json.loads(resp.read().decode('utf-8'))


def main():
    print("=" * 56)
    print("  模擬資料餵送器啟動（虛擬端數據 + 虛擬端畫面）")
    print(f"  後端：{BACKEND}　每 {INTERVAL} 秒一批（Ctrl+C 停止）")
    print("=" * 56)
    frame = 0
    while True:
        frame += 1
        try:
            fish = make_fish(random.randint(6, 10))
            samples = [{'species': f['species'], 'bbox_w_px': round(f['bw'], 1), 'bbox_h_px': round(f['bh'], 1),
                        'depth_m': round(f['depth'], 2), 'length_true_cm': round(f['true_len'], 1)} for f in fish]
            r1 = post('/api/size-estimate', {'frame_id': frame, 'image_w': IMAGE_W, 'fov_h': FOV_H,
                                             'source': 'mock', 'samples': samples})
            img, boxes = draw_frame(fish)
            ok, jpg = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, 85])
            r2 = post('/api/sim-frame', {'image_b64': base64.b64encode(jpg.tobytes()).decode(),
                                         'fov_h': FOV_H, 'detections': boxes})
            print(f"[frame {frame}] 數據 {r1.get('saved')} 尾、畫面 {r2.get('n')} 尾")
        except Exception as e:
            print(f"[frame {frame}] 送出失敗：{e}（後端啟動了嗎？）")
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
