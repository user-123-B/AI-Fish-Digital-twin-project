# ============================================================================
# 檔案 File：16_validate_allometric.py
# 中文：異速生長公式驗證：比較系統使用的 W = a·L^b 係數與文獻（FishBase 等）
# English: Validates the system length–weight coefficients (W = a·L^b) against literature values (FishBase etc.)
# 執行／位置 Usage：python 3_工具程式_Tools/16_validate_allometric.py
# ============================================================================
"""
AI Fish - 異速生長公式驗證（W = a·L^b）：系統係數 vs 文獻

讀 data/tilapia_length_weight_reference.csv
  - FishBase 尼羅吳郭魚 38 筆研究的 a、b（含體長類型、範圍、樣本數、國家）
  - 紅吳郭魚 Jongjaraunsuk & Taparhudee (2022)：270 尾養殖魚，a=0.0196、b=2.9868
與 size_estimator.py 系統使用的係數比較，輸出：
  1. 終端機表格：15/20/25/30/35 cm 的預測體重，系統 vs 文獻中位數，差異 %
  2. 圖_異速生長驗證.png：各研究曲線 + 中間 50% 範圍帶（全長 TL）+ 系統曲線（可放報告）

自己量的魚（選用）：把 data/my_tilapia_measurements_template.csv 複製成
  data/my_tilapia_measurements.csv，填入市場買來的黑/紅吳郭魚全長(cm)與體重(g)，
  本腳本會：① 依魚種擬合自己的 a、b（log-log 迴歸）② 算系統係數對實測體重的誤差 MAPE
           ③ 把實測點畫進圖裡

用法：python 16_validate_allometric.py
"""

import csv
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "2_後端_Backend"))
import paths as P
import math
from pathlib import Path
from statistics import median, quantiles

import size_estimator as se

CSV = P.REFERENCE / 'tilapia_length_weight_reference.csv'
MINE = P.REFERENCE / 'my_tilapia_measurements.csv'
LENGTHS = [15, 20, 25, 30, 35]


def load():
    rows = list(csv.DictReader(CSV.open(encoding='utf-8-sig')))
    for r in rows:
        r['a'], r['b'] = float(r['a']), float(r['b'])
        r['lo'] = float(r['length_min_cm']) if r['length_min_cm'] else None
        r['hi'] = float(r['length_max_cm']) if r['length_max_cm'] else None
    return rows


def covers(r, L):
    """研究的體長範圍有涵蓋 L 才拿來比（外插不可信）；沒寫範圍的也納入"""
    return r['lo'] is None or (r['lo'] <= L <= r['hi'])


def load_mine():
    """讀自己量測的魚（全長 cm、體重 g），略過範例列與空白列"""
    if not MINE.exists():
        return {}
    out = {'black': [], 'red': []}
    for r in csv.DictReader(MINE.open(encoding='utf-8-sig')):
        sp = (r.get('species') or '').strip().lower()
        if sp not in out or '範例' in (r.get('notes') or ''):
            continue
        try:
            L, Wg = float(r['total_length_cm']), float(r['weight_g'])
        except (TypeError, ValueError):
            continue
        if L > 0 and Wg > 0:
            out[sp].append((L, Wg))
    return out


def fit_power(pts):
    """log W = log a + b·log L 最小平方法 → (a, b, R²)"""
    xs = [math.log(L) for L, _ in pts]; ys = [math.log(w) for _, w in pts]
    n = len(pts); mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    la = my - b * mx
    ss_res = sum((y - (la + b * x)) ** 2 for x, y in zip(xs, ys))
    ss_tot = sum((y - my) ** 2 for y in ys)
    return math.exp(la), b, 1 - ss_res / ss_tot if ss_tot else float('nan')


def main():
    rows = load()
    nile = [r for r in rows if r['system_class'] == 'black_tilapia' and r['record_type'] == 'study']
    nile_tl = [r for r in nile if r['length_type'] == 'TL']
    red = [r for r in rows if r['system_class'] == 'red_tilapia']
    sys_b, sys_r = se.ALLOMETRIC['black'], se.ALLOMETRIC['white']
    W = lambda p, L: p['a'] * L ** p['b']

    print(f'文獻：尼羅吳郭魚 {len(nile)} 筆（全長 TL {len(nile_tl)} 筆）、紅吳郭魚 {len(red)} 筆')
    print(f"系統：黑魚 a={sys_b['a']} b={sys_b['b']}　紅魚 a={sys_r['a']} b={sys_r['b']}\n")
    print(f"{'體長':>6} | {'系統黑魚':>9} {'文獻中位(TL)':>12} {'差異':>7} {'研究數':>5} | {'系統紅魚':>9} {'文獻':>8}")
    print('-' * 72)
    for L in LENGTHS:
        lit = [W(r, L) for r in nile_tl if covers(r, L)]
        med = median(lit) if lit else float('nan')
        wb, wr = W(sys_b, L), W(sys_r, L)
        wr_lit = W(red[0], L) if red else float('nan')
        print(f'{L:>4}cm | {wb:>8.0f}g {med:>11.0f}g {(wb - med) / med * 100:>+6.1f}% {len(lit):>5} | {wr:>8.0f}g {wr_lit:>7.0f}g')

    # ---- 自己量測的魚 ----
    mine = load_mine()
    fits = {}
    if mine:
        print('\n[自己量測] data/my_tilapia_measurements.csv')
        for sp, key, name in (('black', 'black', '黑魚'), ('red', 'white', '紅魚')):
            pts = mine.get(sp, [])
            if not pts:
                continue
            p = se.ALLOMETRIC[key]
            mape = sum(abs(W(p, L) - w) / w for L, w in pts) / len(pts) * 100
            line = f'  {name} {len(pts):>3} 尾　系統係數預測體重 MAPE = {mape:.1f}%'
            if len(pts) >= 5:
                a, b, r2 = fit_power(pts)
                fits[sp] = (a, b)
                line += f'　｜自己擬合 a={a:.4f} b={b:.3f} R²={r2:.3f}'
            else:
                line += '　｜（至少 5 尾才擬合 a、b）'
            print(line)
    else:
        print(f'\n[提示] 自己量了魚就存成 {MINE}（格式見 data/my_tilapia_measurements_template.csv），會一起驗證')

    # ---- 圖 ----
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    # 中文字型：Windows 正黑體 / Mac 蘋方 / Linux Noto，依序找第一個有的
    plt.rcParams['font.family'] = 'sans-serif'
    plt.rcParams['font.sans-serif'] = ['Microsoft JhengHei', 'PingFang TC', 'Heiti TC', 'Noto Sans CJK TC',
                                       'Noto Sans CJK JP', 'Noto Sans CJK SC', 'DejaVu Sans']
    plt.rcParams['axes.unicode_minus'] = False

    Ls = [x / 2 for x in range(20, 81)]           # 10–40 cm
    fig, ax = plt.subplots(figsize=(9, 5.6), dpi=160)
    lo_band, hi_band = [], []
    for L in Ls:
        v = sorted(W(r, L) for r in nile_tl if covers(r, L))
        if len(v) >= 4:                      # 中間 50%（四分位距），避免被極端研究撐寬
            q = quantiles(v, n=4)
            lo_band.append(q[0]); hi_band.append(q[2])
        else:
            lo_band.append(None); hi_band.append(None)
    xs = [L for L, a in zip(Ls, lo_band) if a is not None]
    ax.fill_between(xs, [a for a in lo_band if a is not None], [b for b in hi_band if b is not None],
                    color='#9DB4CF', alpha=.35, label=f'FishBase 尼羅吳郭魚 全長研究：中間 50% 範圍（共 {len(nile_tl)} 筆，細線為各研究）')
    for r in nile_tl:
        seg = [L for L in Ls if covers(r, L)]
        if seg:
            ax.plot(seg, [W(r, L) for L in seg], color='#7F98B8', lw=.7, alpha=.6)
    ax.plot(Ls, [W(sys_b, L) for L in Ls], color='#1E3A5F', lw=2.8,
            label=f"系統 黑魚 W={sys_b['a']}·L^{sys_b['b']}（FishBase 綜合）")
    ax.plot(Ls, [W(sys_r, L) for L in Ls], color='#E8455E', lw=2.8, ls='--',
            label=f"系統 紅魚 W={sys_r['a']}·L^{sys_r['b']}（Jongjaraunsuk 2022）")
    for sp, col, mk, name in (('black', '#1E3A5F', 'o', '黑魚'), ('red', '#E8455E', 's', '紅魚')):
        pts = mine.get(sp, []) if mine else []
        if pts:
            ax.scatter([L for L, _ in pts], [w for _, w in pts], color=col, marker=mk, s=36,
                       edgecolor='white', linewidth=.8, zorder=5, label=f'自己量測 {name}（{len(pts)} 尾）')
        if sp in fits:
            a, b = fits[sp]
            ax.plot(Ls, [a * L ** b for L in Ls], color=col, lw=1.4, ls=':',
                    label=f'自己擬合 {name} W={a:.4f}·L^{b:.3f}')
    ax.axhspan(500, 800, color='#F2B84B', alpha=.12)
    ax.text(10.3, 650, '上市規格 500–800 g', color='#B07A10', fontsize=10, va='center')
    ax.set_xlim(10, 40); ax.set_ylim(0, 1500)
    ax.set_xlabel('體長 L (cm)'); ax.set_ylabel('體重 W (g)')
    ax.set_title('異速生長公式驗證：系統係數 vs 文獻', fontsize=14, fontweight='bold')
    ax.grid(alpha=.3); ax.legend(loc='upper left', fontsize=9, framealpha=.95)
    fig.tight_layout()
    out = P.ROOT / '圖_異速生長驗證.png'
    fig.savefig(out)
    print(f'\n[OK] 圖已輸出 → {out}')


if __name__ == '__main__':
    main()
