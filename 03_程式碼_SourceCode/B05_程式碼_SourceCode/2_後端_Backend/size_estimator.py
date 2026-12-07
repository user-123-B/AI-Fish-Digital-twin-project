# ============================================================================
# 檔案 File：size_estimator.py
# 中文：體型估測核心：針孔相機模型把框寬（像素）換算成體長（公分），再以 W = a·L^b 換算體重；含各魚種正常體長範圍
# English: Size-estimation core: pinhole-camera conversion from box width (px) to body length (cm), and weight via W = a·L^b; includes normal length ranges per species
# 執行／位置 Usage：由後端與工具程式匯入
# ============================================================================
"""
AI Fish - 體型估測核心模組（像素 → 體長 → 體重）

原理：
  1. 幾何換算（針孔相機模型）：
     體長(cm) = 框寬(px) × 深度(m) / 焦距(px) × 100
     焦距(px) = 影像寬(px) / (2 × tan(FOV_水平 / 2))
     —— 虛擬端：深度由 Unity 引擎提供；真實端：固定機位深度，可用一尾已知體長反推校正
  2. 異速生長公式：W(g) = a × L(cm)^b
     黑魚(尼羅) a=0.0245, b=2.94（FishBase）；紅魚 a=0.0196, b=2.9868（Jongjaraunsuk 2022）

此模組純函式、無外部相依，方便單元測試與報告重現。
"""

import math

# ===== 魚種資料（學名、異速生長參數、正常範圍）=====
#   black：黑色吳郭魚 = 尼羅吳郭魚 Oreochromis niloticus
#          a、b：FishBase 體長-體重表 29 篇研究綜合估計（幾何平均 a、平均 b）
#   white：紅色吳郭魚（台灣鯛紅色品系）= 莫三比克 × 尼羅吳郭魚雜交種 Oreochromis mossambicus × O. niloticus
#          a、b：Jongjaraunsuk & Taparhudee (2022) Agric. Nat. Resour. 56(1):215-224，養殖紅吳郭魚 270 尾，50–810 g，R²=0.98
#   ※ 程式內部沿用 'white' 當紅魚的鍵（歷史因素）；YOLO 類別名稱統一為 Black_Tilapia / Red_Tilapia（見 CLASS_NAMES，學名見 CLASS_SCI）
#   正常範圍：養殖成長期～上市（約 50 g 到大型個體），體長由 W=a·L^b 反推
#            black 50–1250 g → 約 13–40 cm；white 50–810 g（文獻樣本範圍）→ 約 14–35 cm
SPECIES = {
    'black': {'zh': '黑色吳郭魚', 'common': '尼羅吳郭魚', 'sci': 'Oreochromis niloticus',
              'a': 0.0245, 'b': 2.94, 'L_range': (13.0, 40.0)},
    'white': {'zh': '紅色吳郭魚', 'common': '台灣鯛（紅色品系）', 'sci': 'Oreochromis mossambicus × O. niloticus',
              'a': 0.0196, 'b': 2.9868, 'L_range': (14.0, 35.0)},
    'default': {'zh': '吳郭魚', 'common': '吳郭魚', 'sci': 'Oreochromis sp.',
                'a': 0.0245, 'b': 2.94, 'L_range': (13.0, 40.0)},
}
ALLOMETRIC = {k: {'a': v['a'], 'b': v['b']} for k, v in SPECIES.items()}

# YOLO 類別名稱（真實端資料集 data.yaml 的 names，順序固定）
CLASS_NAMES = ['Black_Tilapia', 'Red_Tilapia']          # YOLO 類別（虛實兩端統一）
CLASS_SCI = ['Oreochromis niloticus', 'Oreochromis mossambicus x niloticus']   # 對應學名
CLASS_SPECIES = ['black', 'white']

# 真實端「族群參考校正」的目標體長（養殖成長期中位數，約 300–400 g）
REF_MEDIAN_CM = 26.0
# 吳郭魚體高 / 體長 ≈ 0.3（側面）；用來從斜放的魚框反推體長
BODY_DEPTH_RATIO = 0.3


def species_of(name):
    """模型類別名稱 → 魚種鍵（black / white / default）。
    學名：Oreochromis niloticus → black；Oreochromis mossambicus x niloticus（紅色雜交種）→ white
    Black_Tilapia → black；Red_Tilapia → white；舊名 black_tilapia / red_tilapia / white_tilapia 也相容"""
    n = (name or '').lower()
    if any(k in n for k in ('mossambicus', 'red', 'white', 'hybrid')):
        return 'white'
    if any(k in n for k in ('niloticus', 'black', 'nile')):
        return 'black'
    return 'default'


def species_info(key):
    s = SPECIES.get(key, SPECIES['default'])
    lo, hi = s['L_range']
    return {'key': key, 'zh': s['zh'], 'common': s['common'], 'sci': s['sci'], 'a': s['a'], 'b': s['b'],
            'L_range': [lo, hi], 'W_range': [estimate_weight_g(lo, key), estimate_weight_g(hi, key)]}


def range_flag(length_cm, species='default'):
    """體長是否在該魚種正常範圍：'ok' / 'small' / 'large'"""
    lo, hi = SPECIES.get(species, SPECIES['default'])['L_range']
    if length_cm < lo:
        return 'small'
    if length_cm > hi:
        return 'large'
    return 'ok'


def body_length_px(w_px, h_px, r=BODY_DEPTH_RATIO):
    """由魚框寬高反推「魚身長度」像素（魚可能斜放）。
    魚身長 L、體高 rL、與水平夾 θ：框寬 = L·cosθ + rL·sinθ，框高 = L·sinθ + rL·cosθ
    → L = sqrt( ((w+h)/(1+r))² + ((w−h)/(1−r))² ) / √2     （θ=0 時 L=w；θ=45° 時 L=(w+h)/((1+r)√2)）"""
    w, h = abs(w_px), abs(h_px)
    if w <= 0 or h <= 0:
        return max(w, h)
    L = math.sqrt(((w + h) / (1 + r)) ** 2 + ((w - h) / (1 - r)) ** 2) / math.sqrt(2)
    return max(L, max(w, h))          # 至少是長邊（避免框比例極端時低估）


def focal_length_px(image_width_px, fov_horizontal_deg):
    """由影像寬與水平 FOV 算焦距（像素）。針孔相機模型。"""
    fov_rad = math.radians(fov_horizontal_deg)
    return image_width_px / (2.0 * math.tan(fov_rad / 2.0))


def estimate_length_cm(bbox_w_px, depth_m, image_width_px, fov_horizontal_deg):
    """
    幾何換算：框寬像素 → 真實體長(cm)。
    體長(m) = 框寬(px) × 深度(m) / 焦距(px)，再 ×100 轉 cm。
    """
    if bbox_w_px <= 0 or depth_m <= 0 or image_width_px <= 0:
        return 0.0
    f_px = focal_length_px(image_width_px, fov_horizontal_deg)
    length_m = bbox_w_px * depth_m / f_px
    return round(length_m * 100.0, 2)


def estimate_weight_g(length_cm, species='default'):
    """異速生長：體長(cm) → 體重(g)。W = a × L^b。"""
    if length_cm <= 0:
        return 0.0
    p = ALLOMETRIC.get(species, ALLOMETRIC['default'])
    w = p['a'] * (length_cm ** p['b'])
    return round(w, 1)


def estimate(bbox_w_px, depth_m, image_width_px, fov_horizontal_deg, species='default'):
    """一次算出體長與體重，回傳 dict。"""
    length_cm = estimate_length_cm(bbox_w_px, depth_m, image_width_px, fov_horizontal_deg)
    weight_g = estimate_weight_g(length_cm, species)
    return {'length_cm': length_cm, 'weight_g': weight_g}


if __name__ == "__main__":
    # 自我測試：640px 影像、水平 FOV 60°、魚在 3m 處、框寬 80px
    IMG_W, FOV, DEPTH, BBOX_W = 640, 60.0, 3.0, 80.0
    f = focal_length_px(IMG_W, FOV)
    print(f"焦距 = {f:.1f} px")
    r = estimate(BBOX_W, DEPTH, IMG_W, FOV, 'black')
    print(f"框寬 {BBOX_W}px @ 深度 {DEPTH}m → 體長 {r['length_cm']} cm, 體重 {r['weight_g']} g")
    # 驗證：距離加倍，體長應加倍（同框寬時魚更遠→更大）
    r2 = estimate(BBOX_W, DEPTH * 2, IMG_W, FOV, 'black')
    print(f"深度加倍 → 體長 {r2['length_cm']} cm（應約為上面的 2 倍）")
