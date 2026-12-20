# ============================================================================
# 檔案 File：underwater_enhance.py
# 中文：水下影像增強：紅色補償與白平衡、CLAHE 提高對比、暗通道去霧，只給 YOLO 看、框畫回原圖
# English: Underwater image enhancement (red compensation + white balance, CLAHE, dark-channel dehazing) applied only before YOLO detection
# 執行／位置 Usage：由後端匯入
# ============================================================================
"""
AI Fish - 水下影像增強（YOLO 偵測前的前處理）

水下影像兩大問題：
  1. 色偏：水會先吸收紅光 → 畫面偏藍綠、紅魚看起來發暗
  2. 霧化：懸浮顆粒散射 → 對比低、遠處的魚糊成一片

三個步驟（都是 OpenCV 傳統方法，不需訓練，640×480 約數十毫秒，邊緣端可跑）：
  white_balance()  紅色通道補償（Ancuti et al., 2018）+ 灰世界白平衡 → 修正藍綠色偏
  clahe()          只對 LAB 的亮度通道做 CLAHE → 提高對比，顏色不失真
  dehaze()         水下暗通道先驗 UDCP（只用 G、B 通道，Drews et al., 2013）+ 導向濾波 → 去霧

模式（enhance(img, mode)）：
  'off'    不處理
  'auto'   先量測色偏與霧度，有需要才做（預設；陸上拍的照片不會被亂調色）
  'color'  只做色彩校正 + CLAHE
  'full'   色彩校正 + CLAHE + 除霧

重要：增強後的影像只拿給 YOLO 看，偵測框畫回原圖。影像尺寸不變，所以框座標可直接沿用。

自我測試：python underwater_enhance.py 圖片.jpg   → 輸出 圖片_enhanced.jpg 與量測結果
"""

import time

import cv2
import numpy as np

# 自動模式門檻（依情況可調）
CAST_THRESHOLD = 0.80     # 紅 / 藍綠平均 < 0.80 視為水下色偏
HAZE_THRESHOLD = 0.45     # UDCP 暗通道平均 > 0.45，且
CONTRAST_MAX = 0.12
MAX_SIDE = 1280          # 超過這個邊長先縮小再增強       # 亮度對比 < 0.12 才視為有霧（亮色背景的陸上照片暗通道也高，但對比高，不能誤判）


# ---------------------------------------------------------------- 量測
def measure(img):
    """回傳 {cast: 紅/藍綠比, haze: 霧度 0~1, contrast: RMS 對比}"""
    f = img.astype(np.float32) / 255.0
    b, g, r = f[..., 0].mean(), f[..., 1].mean(), f[..., 2].mean()
    cast = r / max((g + b) / 2, 1e-6)
    dark = _udcp_dark(f, 15)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
    return {'cast': round(float(cast), 3), 'haze': round(float(dark.mean()), 3),
            'contrast': round(float(gray.std()), 3)}


# ---------------------------------------------------------------- 1. 色彩校正
def white_balance(img, alpha=1.0):
    """紅色通道補償 + 灰世界白平衡。
    紅通道在水下衰減最多，先用綠通道把紅色補回來（綠通道保留較好），再把三通道平均拉到一致。"""
    f = img.astype(np.float32) / 255.0
    b, g, r = f[..., 0], f[..., 1], f[..., 2]
    mr, mg = r.mean(), g.mean()
    r = r + alpha * (mg - mr) * (1.0 - r) * g          # 紅色補償（Ancuti 2018）
    out = np.stack([b, g, np.clip(r, 0, 1)], axis=-1)
    means = out.reshape(-1, 3).mean(axis=0)
    out = out * (means.mean() / np.maximum(means, 1e-6))  # 灰世界
    return (np.clip(out, 0, 1) * 255).astype(np.uint8)


# ---------------------------------------------------------------- 2. 對比增強
def clahe(img, clip=2.0, grid=8):
    """只對 LAB 的 L（亮度）做 CLAHE，色度 a、b 不動 → 對比提高但顏色不變"""
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)
    l = cv2.createCLAHE(clipLimit=clip, tileGridSize=(grid, grid)).apply(l)
    return cv2.cvtColor(cv2.merge([l, a, b]), cv2.COLOR_LAB2BGR)


# ---------------------------------------------------------------- 3. 除霧
def _udcp_dark(f, patch):
    """水下暗通道：只取 G、B 的最小值（紅光水下本來就弱，用它會誤判成有霧）"""
    m = np.minimum(f[..., 0], f[..., 1])
    return cv2.erode(m, cv2.getStructuringElement(cv2.MORPH_RECT, (patch, patch)))


def _guided_filter(guide, src, r, eps):
    """導向濾波（He et al.）：讓透射率圖貼齊物體邊緣，避免魚的輪廓出現光暈"""
    mean = lambda x: cv2.boxFilter(x, cv2.CV_32F, (r, r))
    mi, mp = mean(guide), mean(src)
    cov = mean(guide * src) - mi * mp
    var = mean(guide * guide) - mi * mi
    a = cov / (var + eps)
    b = mp - a * mi
    return mean(a) * guide + mean(b)


def dehaze(img, patch=15, omega=0.85, t_min=0.15):
    """水下暗通道先驗去霧：I = J·t + A·(1-t) → J = (I - A) / t + A"""
    f = img.astype(np.float32) / 255.0
    dark = _udcp_dark(f, patch)
    # 背景光 A：暗通道最亮的前 0.1% 像素在原圖的平均
    n = max(1, dark.size // 1000)
    idx = np.argpartition(dark.ravel(), -n)[-n:]
    A = f.reshape(-1, 3)[idx].mean(axis=0)
    # 透射率 t（只用 G、B）
    norm = np.minimum(f[..., 0] / max(A[0], 1e-6), f[..., 1] / max(A[1], 1e-6))
    t = 1.0 - omega * cv2.erode(norm, cv2.getStructuringElement(cv2.MORPH_RECT, (patch, patch)))
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
    t = np.clip(_guided_filter(gray, t.astype(np.float32), 40, 1e-3), t_min, 1.0)
    J = (f - A) / t[..., None] + A
    return (np.clip(J, 0, 1) * 255).astype(np.uint8)


# ---------------------------------------------------------------- 串起來
def enhance(img, mode='auto'):
    """回傳 (增強後影像, info)。info = {mode, applied:[...], cast, haze, contrast, ms}"""
    t0 = time.perf_counter()
    info = {'mode': mode, 'applied': []}
    if mode == 'off' or img is None:
        return img, info
    H, W = img.shape[:2]
    if max(H, W) > MAX_SIDE:                       # 大圖先縮小處理再放回原尺寸（避免除霧時記憶體不足）
        k = MAX_SIDE / max(H, W)
        small = cv2.resize(img, (int(W * k), int(H * k)), interpolation=cv2.INTER_AREA)
        out, info = enhance(small, mode)
        return (cv2.resize(out, (W, H), interpolation=cv2.INTER_LINEAR) if info['applied'] else img), info
    info.update(measure(img))
    out = img
    need_color = mode in ('color', 'full') or (mode == 'auto' and info['cast'] < CAST_THRESHOLD)
    need_haze = mode == 'full' or (mode == 'auto' and info['haze'] > HAZE_THRESHOLD
                                   and info['contrast'] < CONTRAST_MAX)
    if need_haze:                      # 先去霧再調色：去霧會用到原始的藍綠背景光
        out = dehaze(out); info['applied'].append('dehaze')
    if need_color:
        out = white_balance(out); info['applied'].append('white_balance')
    if need_color or need_haze:
        out = clahe(out); info['applied'].append('clahe')
    info['ms'] = round((time.perf_counter() - t0) * 1000, 1)
    return out, info


if __name__ == '__main__':
    import sys
    from pathlib import Path
    if len(sys.argv) < 2:
        print('用法：python underwater_enhance.py 圖片.jpg [off|auto|color|full]'); sys.exit(0)
    p = Path(sys.argv[1]); mode = sys.argv[2] if len(sys.argv) > 2 else 'full'
    img = cv2.imread(str(p))
    out, info = enhance(img, mode)
    print('增強前', measure(img)); print('增強後', measure(out)); print(info)
    dst = p.with_name(p.stem + '_enhanced.jpg')
    cv2.imwrite(str(dst), np.hstack([img, out]))
    print('左原圖、右增強 →', dst)
