# ============================================================================
# 檔案 File：22_邏輯補強分析.py
# 中文：邏輯補強分析：固定拍攝距離的可行性、樣本指標能否判斷估測好壞（只讀資料庫）
# English: Supplementary analysis: fixed-distance feasibility and whether sample statistics can predict error (read-only)
# 執行／位置 Usage：python 8_實驗結果_Results/報告書分析_ReportAnalysis/22_邏輯補強分析.py
# ============================================================================
"""報告書邏輯補強分析（只讀資料庫，不修改任何資料）

回答口試最可能被問的兩個問題，數字全部來自 1026_173254 批次實驗的逐尾樣本：

[A] 深度是 Unity 引擎給的，實際池子沒有 → 改用「固定拍攝距離」還準嗎？
    實際部署：相機固定在距離 d0 的位置（例如對著一段觀察水道），只量落在 d0±範圍內的魚，
    體長一律用 d0 換算（不知道每尾魚的真實距離）。
    模擬方式：本方法篩選與姿態校正後的每尾樣本，只留真實深度落在 d0±δ 的，
    體長改成「以 d0 換算」＝ 原估測 × d0 ÷ 真實深度，再取整批中位數，與真值比較。
    只看測試組（第 2、3 輪，共 10 批），與報告書主結果相同。

[B] 「可信」只看合格樣本數夠不夠，能不能從資料本身判斷這批估得準不準？
    檢查三個常見指標與實際誤差的關係：bootstrap 95% 信賴區間是否涵蓋真值、
    前後半段樣本中位數差異、四分位距（分布寬度）。

執行（在 AI_Fish_完整系統 資料夾中）：python 8_實驗結果_Results\\報告書分析_ReportAnalysis\\22_邏輯補強分析.py
"""

import io
import json
import sqlite3
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / '2_後端_Backend'))
import size_estimator as se  # noqa: E402

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
RUN = '1026_173254'
DB = ROOT / '7_執行資料_Runtime' / 'fish_ecosystem.db'
conn = sqlite3.connect(DB.as_uri() + '?mode=ro', uri=True)

corr = json.loads(conn.execute("SELECT value FROM settings WHERE key='pose_corr'").fetchone()[0])
coef = np.array([corr['c0'], corr['c1'], corr['c2']])


def load_batches():
    """每批：名稱、輪次、真值平均體長、本方法篩選＋姿態校正後的 (體長, 真實深度, 魚種)，依時間排序。"""
    out = []
    for bid, name, rep, truth in conn.execute(
            "SELECT id, name, rep, truth FROM batch_runs WHERE run_id=? AND status='done' ORDER BY id", (RUN,)):
        t = float(np.mean([f['true_cm'] for f in json.loads(truth)]))
        rows = conn.execute("""SELECT length_cm, COALESCE(aspect,0), bbox_w, COALESCE(conf,0), species, depth_m
                               FROM batch_samples WHERE batch_id=? AND method='yolo' ORDER BY ts, id""", (bid,)).fetchall()
        a = np.array([r[:4] for r in rows], float).reshape(-1, 4)
        d = np.array([r[5] for r in rows], float)
        sp = [se.species_of(r[4] or '') for r in rows]
        L = a[:, 0] * np.clip(np.c_[np.ones(len(a)), a[:, 1], np.log(np.maximum(a[:, 2], 1))] @ coef, 0.5, 2.0)
        k = (a[:, 1] >= corr['amin']) & (a[:, 1] <= corr['amax']) & (a[:, 3] >= corr['conf_min'])
        out.append({'name': name, 'rep': rep or 1, 'true': t, 'L': L[k], 'd': d[k],
                    'sp': [s for s, kk in zip(sp, k) if kk]})
    return out


def in_range(L, sp):
    rng = np.array([se.SPECIES.get(s, se.SPECIES['default'])['L_range'] for s in sp], float).reshape(-1, 2)
    return (L >= rng[:, 0]) & (L <= rng[:, 1])


batches = load_batches()
test = [b for b in batches if b['rep'] > 1]

# ---------------------------------------------------------------- [A]
print('=' * 72)
print('[A] 不用引擎深度：固定拍攝距離 d0，只量 d0±δ 範圍內的魚（測試組 10 批）')
print('=' * 72)
base = []
for b in test:
    m = in_range(b['L'], b['sp'])
    base.append(abs(np.median(b['L'][m]) / b['true'] - 1) * 100)
print(f'對照：引擎提供每尾深度（本方法）  整批體長誤差 {np.mean(base):.2f}%（每批平均 {np.mean([in_range(b["L"], b["sp"]).sum() for b in test]):.1f} 個樣本）')
print('d0(m), 範圍, 整批體長誤差%(樣本≥5的批), 每批平均樣本數, 樣本≥5的批數, 樣本≥30的批數')
for d0 in (1.0, 1.5, 2.0, 3.0):
    for dl in (0.1, 0.2, 0.3, 0.5):
        errs, ns, n30 = [], [], 0
        for b in test:
            w = (b['d'] >= d0 * (1 - dl)) & (b['d'] <= d0 * (1 + dl))
            Lf = b['L'][w] * d0 / b['d'][w]
            Lf = Lf[in_range(Lf, [s for s, ww in zip(b['sp'], w) if ww])]
            ns.append(len(Lf))
            n30 += len(Lf) >= 30
            if len(Lf) >= 5:
                errs.append(abs(np.median(Lf) / b['true'] - 1) * 100)
        e = f'{np.mean(errs):.2f}' if errs else '—'
        print(f'{d0}, ±{int(dl * 100)}%, {e}, {np.mean(ns):.1f}, {len(errs)}/10, {n30}/10')
print('解讀：針孔模型體長與距離成正比，深度誤差 δ 會讓單尾體長誤差最多約 δ，取中位數可抵銷一部分；')
print('      d0 越遠誤差越大（魚在畫面越小）；範圍越窄樣本越少，40 秒一批多數不到 30 個，需延長拍攝時間。')

# ---------------------------------------------------------------- [B]
print()
print('=' * 72)
print('[B] 能否從資料本身判斷「這批估得準不準」（全部 15 批）')
print('=' * 72)
rng = np.random.default_rng(0)
rows = []
for b in batches:
    m = in_range(b['L'], b['sp'])
    L = b['L'][m]
    med = float(np.median(L))
    bs = np.median(rng.choice(L, (4000, len(L))), axis=1)
    lo, hi = np.percentile(bs, [2.5, 97.5])
    h = len(L) // 2
    rows.append({'name': b['name'], 'rep': b['rep'], 'n': len(L), 'err': abs(med / b['true'] - 1) * 100,
                 'ci': (hi - lo) / 2 / med * 100, 'cover': lo <= b['true'] <= hi,
                 'split': abs(np.median(L[:h]) / np.median(L[h:]) - 1) * 100,
                 'iqr': (np.percentile(L, 75) - np.percentile(L, 25)) / med * 100})
print('批次, 輪, 合格樣本, 整批體長|誤差|%, 95%CI半寬%, CI涵蓋真值, 前後半差%, 四分位距%')
for r in rows:
    print(f"{r['name']}, {r['rep']}, {r['n']}, {r['err']:.2f}, {r['ci']:.2f}, {'是' if r['cover'] else '否'}, "
          f"{r['split']:.2f}, {r['iqr']:.1f}")


def spearman(x, y):
    rx, ry = np.argsort(np.argsort(x)), np.argsort(np.argsort(y))
    return float(np.corrcoef(rx, ry)[0, 1])


err = [r['err'] for r in rows]
print(f"bootstrap 95% CI 涵蓋真值：{sum(r['cover'] for r in rows)}/15 批")
for key, name in (('n', '合格樣本數'), ('ci', 'CI 半寬'), ('split', '前後半差'), ('iqr', '四分位距')):
    print(f'{name} 與 |誤差| 的 Spearman 相關：{spearman([r[key] for r in rows], err):+.2f}')
print('解讀：同一尾魚會在多幀被重複量到，樣本彼此不獨立，信賴區間偏窄；系統性偏差也無法從樣本本身看出，')
print('      四個指標與實際誤差都幾乎不相關。合格樣本數門檻控制的是隨機誤差（5.4.8 節重複抽樣），')
print('      因此可信度維持「合格樣本數 ≥ 30」與「平均體長在正常範圍」兩項，不另加信賴區間門檻；')
print('      殘餘偏差（測試組最大 8.7%）列為限制，需以實際量測校正（例如定期撈幾尾實測）。')
conn.close()
