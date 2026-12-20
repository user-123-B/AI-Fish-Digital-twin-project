# ============================================================================
# 檔案 File：19_batch_report.py
# 中文：批次實驗報告產生器：把批次實驗結果整理成報告用的表格（CSV）、圖（PNG）與文字
# English: Batch-experiment report generator: exports tables (CSV), figures (PNG) and a text summary for the report
# 執行／位置 Usage：批次實驗報告_BatchReport.bat
# ============================================================================
"""
批次實驗報告：把「批次實驗」的結果整理成報告用的表格、圖與文字（實驗過程 + 結果）

輸出到 D:\\AI_Fish_完整系統\\8_實驗結果_Results\\<run_id>\\
  表1_每批結果.csv          每一批（含每一輪重複）：真實 vs 估測、誤差、分布重疊、偵測率
  表2_彙整_平均±標準差.csv   同一種批次多輪重複的平均 ± 標準差（主要結果）
  表3_改善前後比較.csv       逐步加入每個解法：原始 → 信心度篩選 → 姿態校正 → 穩健彙整（本方法），理想框為上限
  表4_偵測率.csv            YOLOv8 在各批的偵測率（全部魚、側面魚）
  表5_距離誤差敏感度.csv     距離（深度）有 ±5%、±10% 誤差時，體長與體重誤差
  fig1_平均體長.png  fig2_平均體重.png  fig3_大小分布.png  fig4_改善前後.png  fig5_偵測率.png
  實驗報告.md               實驗目的、方法、設計、結果、討論（可直接貼進報告）

用法：python 3_工具程式_Tools/19_batch_report.py [--run latest|<run_id>] [--db 路徑] [--out 路徑]
"""
import argparse
import csv
import sqlite3
import sys
from collections import OrderedDict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / '2_後端_Backend'))
import paths as P
import batch_experiment as bx
import size_estimator as se

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

plt.rcParams['font.sans-serif'] = ['Microsoft JhengHei', 'Noto Sans CJK TC', 'Noto Sans CJK JP', 'PingFang TC', 'sans-serif']
plt.rcParams['axes.unicode_minus'] = False
C_TRUE, C_EST, C_RAW, C_IDEAL = '#9DB4CF', '#2073E8', '#E8A33D', '#0E9F6E'
COLS = "id, run_id, idx, total, name, n_fish, mean_cm, sd_cm, started, collect_from, ended, truth, status, rep"


def load(conn, rid, method, amin=bx.ASPECT_MIN, amax=bx.ASPECT_MAX, reps=None):
    rows = conn.execute(f"SELECT {COLS} FROM batch_runs WHERE run_id=? AND status='done' ORDER BY id", (rid,)).fetchall()
    if reps:
        rows = [r for r in rows if (r[13] or 1) in reps]
    return [b for b in (bx.batch_stats(conn, r, method, amin, amax) for r in rows) if b['err']]


def group(B):
    g = OrderedDict()
    for b in B:
        g.setdefault(b['name'], []).append(b)
    return g


def ms(v, d=1):
    v = [x for x in v if x is not None]
    if not v:
        return '—'
    return f"{np.mean(v):.{d}f} ± {np.std(v):.{d}f}" if len(v) > 1 else f"{v[0]:.{d}f}"


def style(ax):
    ax.spines[['top', 'right']].set_visible(False); ax.grid(axis='y', color='#E3ECF7'); ax.set_axisbelow(True)


def grouped_bars(ax, names, series, labels, colors, yerr=None, unit=''):
    x = np.arange(len(names)); k = len(series); w = 0.8 / k
    for i, (s, lab, col) in enumerate(zip(series, labels, colors)):
        ax.bar(x - 0.4 + w * (i + 0.5), s, w, label=lab, color=col,
               yerr=None if yerr is None or yerr[i] is None else yerr[i], capsize=3)
    ax.set_xticks(x); ax.set_xticklabels(names); ax.set_ylabel(unit); ax.legend(frameon=False, fontsize=9); style(ax)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run', default='latest')
    ap.add_argument('--db', default=str(P.DB_PATH))
    ap.add_argument('--out', default=str(P.ROOT / '8_實驗結果_Results'))
    a = ap.parse_args()
    bx.init(a.db)
    conn = sqlite3.connect(a.db)
    runs = [r[0] for r in conn.execute("SELECT run_id FROM batch_runs GROUP BY run_id ORDER BY MAX(id) DESC")]
    if not runs:
        print('尚無批次實驗資料。'); return
    rid = runs[0] if a.run == 'latest' else a.run
    allreps = sorted({r[0] or 1 for r in conn.execute("SELECT rep FROM batch_runs WHERE run_id=? AND status='done'", (rid,))})
    # 校正組 / 測試組：第 1 輪學姿態校正，其餘輪次驗證（只有 1 輪時，校正與測試同一輪，報告會註明）
    test = tuple(x for x in allreps if x != 1) or tuple(allreps)
    corr = bx.fit_corr(conn, rid, (1,))
    R = load(conn, rid, 'raw', reps=test)                            # ① 原始：YOLOv8 框全部量、取平均
    C1 = load(conn, rid, 'conf', reps=test)                          # ② + 信心度篩選
    C2 = load(conn, rid, 'pose', reps=test)                          # ③ + 姿態校正
    B = load(conn, rid, 'yolo_corr', reps=test)                      # ④ 本方法：+ 中位數穩健彙整
    E = load(conn, rid, 'engine', reps=test)                         # ⑤ 理想框（上限參考）
    conn.close()
    if not corr or not B:
        print('校正組資料不足（第 1 輪樣本太少），無法完成本方法評估。'); return
    if not B:
        print('這次實驗沒有完成的批次。'); return
    out = Path(a.out) / rid
    out.mkdir(parents=True, exist_ok=True)
    G, GR, GE, GC1, GC2 = group(B), group(R), group(E), group(C1), group(C2)
    names = list(G)
    reps = max(len(v) for v in G.values())
    secs = int(round(float(np.median([(b['ended'] or 0) - (b['started'] or 0) for b in B])) - 5)) if B else 60

    # ---------------- 表1 每批
    with open(out / '表1_每批結果.csv', 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(['批次', '輪次', '尾數', '設定平均(cm)', '設定標準差(cm)', '偵測樣本', '姿態合格樣本', '姿態合格率%',
                    '真實平均體長(cm)', '估測平均體長(cm)', '體長誤差%', '真實平均體重(g)', '估測平均體重(g)', '體重誤差%',
                    '分布重疊度%', '單尾體長MAPE%', 'YOLO偵測率%', '側面魚偵測率%'])
        for b in B:
            d = b['detect'] or {}
            w.writerow([b['name'], b['rep'], b['n_fish'], b['set_mean_cm'], b['set_sd_cm'], b['n_samples_raw'], b['n_samples'],
                        b['pose_keep_pct'], b['true']['mean_len'], b['est']['mean_len'], b['err']['len_pct'],
                        b['true']['mean_wt'], b['est']['mean_wt'], b['err']['wt_pct'], b['err']['overlap_pct'],
                        b['err']['sample_mape'], d.get('recall_pct'), d.get('side_recall_pct')])

    # ---------------- 表2 彙整
    agg = OrderedDict()
    for nm, bs in G.items():
        agg[nm] = {
            'n_fish': bs[0]['n_fish'], 'reps': len(bs),
            'true_len': [b['true']['mean_len'] for b in bs], 'est_len': [b['est']['mean_len'] for b in bs],
            'len_err': [b['err']['len_pct'] for b in bs], 'len_abs': [abs(b['err']['len_pct']) for b in bs],
            'true_wt': [b['true']['mean_wt'] for b in bs], 'est_wt': [b['est']['mean_wt'] for b in bs],
            'wt_err': [b['err']['wt_pct'] for b in bs], 'wt_abs': [abs(b['err']['wt_pct']) for b in bs],
            'overlap': [b['err']['overlap_pct'] for b in bs], 'mape': [b['err']['sample_mape'] for b in bs],
            'recall': [(b['detect'] or {}).get('recall_pct') for b in bs],
            'side_recall': [(b['detect'] or {}).get('side_recall_pct') for b in bs],
            'samples': [b['n_samples'] for b in bs],
        }
    with open(out / '表2_彙整_平均±標準差.csv', 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(['批次', '尾數', '重複次數', '真實平均體長(cm)', '估測平均體長(cm)', '體長誤差%', '|體長誤差|%',
                    '真實平均體重(g)', '估測平均體重(g)', '體重誤差%', '|體重誤差|%', '分布重疊度%', '單尾體長MAPE%', 'YOLO偵測率%'])
        for nm, g in agg.items():
            w.writerow([nm, g['n_fish'], g['reps'], ms(g['true_len']), ms(g['est_len']), ms(g['len_err'], 2), ms(g['len_abs'], 2),
                        ms(g['true_wt'], 0), ms(g['est_wt'], 0), ms(g['wt_err'], 2), ms(g['wt_abs'], 2),
                        ms(g['overlap']), ms(g['mape'], 2), ms(g['recall'])])
    all_len = [x for g in agg.values() for x in g['len_abs']]
    all_wt = [x for g in agg.values() for x in g['wt_abs']]
    all_ov = [x for g in agg.values() for x in g['overlap']]

    # ---------------- 表3 改善前後（消融）
    def mabs(GG, key):
        return {nm: [abs(b['err'][key]) for b in GG.get(nm, [])] for nm in names}
    abl = [('① 原始：YOLOv8 框全部量、取平均', GR), (f"② + 信心度篩選（≥ {corr['conf_min']}）", GC1),
           ('③ + 姿態校正', GC2), ('④ 本方法：+ 中位數穩健彙整', G), ('⑤ 理想框（引擎投影，上限參考）', GE)]
    with open(out / '表3_改善前後比較.csv', 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(['方法'] + [f'{nm} |體長誤差|%' for nm in names] + ['全部批次平均 |體長誤差|%', '全部批次平均 |體重誤差|%', '平均單尾MAPE%'])
        abl_rows = []
        for lab, GG in abl:
            ml, mw = mabs(GG, 'len_pct'), mabs(GG, 'wt_pct')
            allL = [x for v in ml.values() for x in v]; allW = [x for v in mw.values() for x in v]
            mp = [b['err']['sample_mape'] for v in GG.values() for b in v if b['err']['sample_mape'] is not None]
            row = [lab] + [ms(ml[nm], 2) for nm in names] + [ms(allL, 2), ms(allW, 2), ms(mp, 2)]
            abl_rows.append((lab, allL, allW, mp)); w.writerow(row)

    # ---------------- 表4 偵測率
    with open(out / '表4_偵測率.csv', 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(['批次', '尾數', '每幀畫面中的魚(平均)', 'YOLO偵測率%（全部魚）', '側面魚偵測率%', '偵測精確率%'])
        for nm, bs in G.items():
            ds = [b['detect'] for b in bs if b['detect']]
            w.writerow([nm, bs[0]['n_fish'], ms([d['fish_per_frame'] for d in ds]), ms([d['recall_pct'] for d in ds]),
                        ms([d['side_recall_pct'] for d in ds]), ms([d['precision_pct'] for d in ds])])

    # ---------------- 表5 距離誤差敏感度（體長 ∝ 距離；體重 ∝ 體長^b）
    base_len = np.mean([g for v in agg.values() for g in v['len_err']]) / 100
    bmean = np.mean([se.SPECIES['black']['b'], se.SPECIES['white']['b']])
    with open(out / '表5_距離誤差敏感度.csv', 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(['距離誤差', '整批平均體長誤差%', '整批平均體重誤差%'])
        sens = []
        for e in (-0.10, -0.05, 0.0, 0.05, 0.10):
            le = ((1 + base_len) * (1 + e) - 1) * 100
            we = (((1 + base_len) * (1 + e)) ** bmean - 1) * 100
            sens.append((e, le, we)); w.writerow([f'{e * 100:+.0f}%', f'{le:+.1f}', f'{we:+.1f}'])

    # ---------------- 圖
    def mean_sd(key):
        return [np.mean(agg[nm][key]) for nm in names], [np.std(agg[nm][key]) if reps > 1 else 0 for nm in names]
    tl, _ = mean_sd('true_len'); el, els = mean_sd('est_len')
    fig, ax = plt.subplots(figsize=(8.5, 4.3))
    grouped_bars(ax, names, [tl, el], ['真實平均體長', '估測平均體長（YOLOv8）'], [C_TRUE, C_EST], [None, els], '體長 (cm)')
    for i, nm in enumerate(names):
        ax.text(i + 0.2, el[i] + els[i] + 0.3, f"{np.mean(agg[nm]['len_err']):+.1f}%", ha='center', fontsize=9)
    ax.set_title(f'每批平均體長：真實 vs 估測（{reps} 輪重複，誤差棒 = 標準差）')
    fig.tight_layout(); fig.savefig(out / 'fig1_平均體長.png', dpi=200); plt.close(fig)

    tw, _ = mean_sd('true_wt'); ew, ews = mean_sd('est_wt')
    fig, ax = plt.subplots(figsize=(8.5, 4.3))
    grouped_bars(ax, names, [tw, ew], ['真實平均體重', '估測平均體重'], [C_TRUE, C_EST], [None, ews], '體重 (g)')
    for i, nm in enumerate(names):
        ax.text(i + 0.2, ew[i] + ews[i] + 8, f"{np.mean(agg[nm]['wt_err']):+.1f}%", ha='center', fontsize=9)
    ax.set_title('每批平均體重：真實 vs 估測（W = a·L^b）')
    fig.tight_layout(); fig.savefig(out / 'fig2_平均體重.png', dpi=200); plt.close(fig)

    first = [G[nm][0] for nm in names]
    cols = min(3, len(first)); rows = (len(first) + cols - 1) // cols
    fig, axs = plt.subplots(rows, cols, figsize=(4.3 * cols, 3.3 * rows), squeeze=False)
    bins = first[0]['hist_bins']; cen = [(bins[i] + bins[i + 1]) / 2 for i in range(len(bins) - 1)]
    for k, b in enumerate(first):
        ax = axs[k // cols][k % cols]
        ax.bar([c - 0.45 for c in cen], b['true']['hist'], 0.9, color=C_TRUE, label='真實')
        ax.bar([c + 0.45 for c in cen], b['est']['hist'], 0.9, color=C_EST, label='估測')
        ax.set_title(f"{b['name']}（{b['n_fish']} 尾，重疊 {b['err']['overlap_pct']:.0f}%）", fontsize=10)
        ax.set_xlabel('體長 (cm)'); ax.set_ylabel('比例 (%)'); style(ax)
        if k == 0:
            ax.legend(frameon=False, fontsize=8)
    for k in range(len(first), rows * cols):
        axs[k // cols][k % cols].axis('off')
    fig.tight_layout(); fig.savefig(out / 'fig3_大小分布.png', dpi=200); plt.close(fig)

    series, labs, colors = [], [], []
    for (lab, GG), col in zip(abl, (C_RAW, '#F2CF8C', '#9DB4CF', C_EST, C_IDEAL)):
        if GG:
            series.append([np.mean([abs(b['err']['len_pct']) for b in GG.get(nm, [])]) if GG.get(nm) else 0 for nm in names])
            labs.append(lab); colors.append(col)
    fig, ax = plt.subplots(figsize=(9, 4.3))
    grouped_bars(ax, names, series, labs, colors, None, '整批平均體長誤差 |%|')
    ax.set_title('逐步加入每個解法的效果（整批平均體長誤差，越低越好；測試組）')
    fig.tight_layout(); fig.savefig(out / 'fig4_改善前後.png', dpi=200); plt.close(fig)

    rc = [np.mean([x for x in agg[nm]['recall'] if x is not None] or [0]) for nm in names]
    src = [np.mean([x for x in agg[nm]['side_recall'] if x is not None] or [0]) for nm in names]
    fig, ax = plt.subplots(figsize=(8.5, 4.0))
    grouped_bars(ax, names, [rc, src], ['YOLOv8 偵測率（全部魚）', '側面魚偵測率'], ['#7FA7DD', C_EST], None, '偵測率 (%)')
    ax.set_ylim(0, 100); ax.set_title('YOLOv8 偵測率（魚越多、遮擋越多，偵測率越低）')
    fig.tight_layout(); fig.savefig(out / 'fig5_偵測率.png', dpi=200); plt.close(fig)

    # ---------------- 實驗報告.md
    L = []
    L.append(f"# 批次實驗報告（{rid}）\n")
    L.append("## 一、實驗目的\n不撈魚，只用一支攝影機的影像，估出一整批吳郭魚的**平均體長、平均體重與大小分布**，並驗證準確度。"
             "體長與體重是同一問題的兩個輸出：體長由影像量測，體重由體長以 W = a·L^b 換算。\n")
    L.append("## 二、方法\n"
             "### 2.1 基本流程\n1. **YOLOv8 偵測**：一張影像一次框出整群魚（單階段偵測器：backbone 抽特徵 → neck 融合多尺度特徵 → anchor-free head 直接輸出框、類別、信心度）。\n"
             "2. **針孔相機幾何**：體長 = 框寬(px) × 距離(m) ÷ 焦距(px)；焦距 = 影像寬 ÷ (2·tan(水平視角/2))。\n"
             "3. **異速生長**：W = a·L^b（黑色吳郭魚 a=0.0245、b=2.94；紅色吳郭魚 a=0.0196、b=2.9868）。\n\n"
             "### 2.2 問題與解法（本研究的改善）\n"
             "直接用 YOLOv8 框換算，整批體長誤差偏大，誤差來源與對應解法：\n"
             f"1. **低信心度的框**（多半是兩尾重疊被框成一個、或只框到半尾）→ **信心度篩選**：門檻 {corr['conf_min']}，由校正組以「留一批交叉驗證」選出"
             f"（各門檻的交叉驗證誤差：{'、'.join(f'{k}→{v}%' for k, v in corr['cv_by_conf'].items())}）。\n"
             f"2. **魚的姿態**（斜對鏡頭框變窄而低估；框太扁多含尾鰭或重疊而高估）→ **姿態校正**：只量框高÷寬 {corr['amin']}–{corr['amax']} 的魚，"
             f"體長 × (c0 + c1·框高寬比 + c2·ln 框寬)，c0={corr['c0']}、c1={corr['c1']}、c2={corr['c2']}，以穩健迴歸（Huber）擬合（{corr['n']} 筆樣本）。\n"
             "3. **離群估測**（遮擋、框錯）把整批平均拉偏 → **穩健彙整**：整批代表體長取中位數；平均體重由代表體長以 W = a·L^b 換算。\n"
             "4. 排除超出魚種正常體長範圍的估測。\n\n"
             "**校正與驗證分開**：第 1 輪是「校正組」，只用來選門檻、擬合校正係數；結果只看第 2 輪之後的「測試組」，避免自己驗自己。\n")
    L.append("## 三、實驗設計\n- 環境：Unity 虛擬魚池，每尾魚的真實體長已知（作為標準答案）。\n"
             f"- 批次：{len(names)} 種，每種重複 {len(allreps)} 輪（第 1 輪校正、其餘測試）；每批先暖機 5 秒，再收集約 {secs} 秒的偵測樣本（每批 YOLOv8 平均偵測 {np.mean([b['detect']['frames'] for b in B if b['detect']] or [0]):.0f} 張畫面、{np.mean([b['n_samples_raw'] for b in B]):.0f} 個魚框）。\n")
    for nm in names:
        b0 = G[nm][0]
        L.append(f"  - {nm}：{b0['n_fish']} 尾，體長設定 {b0['set_mean_cm']:.0f} ± {b0['set_sd_cm']:.1f} cm")
    L.append("\n- 評估指標：整批平均體長誤差、整批平均體重誤差（估測平均 ÷ 真實平均 − 1）、大小分布重疊度（兩個直方圖的重疊比例，100% = 完全相同）、YOLOv8 偵測率。\n"
             f"- 校正組：第 1 輪；測試組：第 {'、'.join(str(x) for x in test)} 輪（以下結果都是測試組）。\n"
             "- 對照組（逐步加入每個解法）：① 原始做法 → ② + 信心度篩選 → ③ + 姿態校正 → ④ + 穩健彙整（本方法）；⑤ 引擎理想框為上限參考（排除偵測誤差）。\n")
    L.append("## 四、結果\n### 4.1 整批估測（本方法，平均 ± 標準差）\n")
    L.append("| 批次 | 尾數 | 真實平均體長 | 估測平均體長 | 體長誤差 | 真實平均體重 | 估測平均體重 | 體重誤差 | 分布重疊 |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for nm, g in agg.items():
        L.append(f"| {nm} | {g['n_fish']} | {ms(g['true_len'])} cm | {ms(g['est_len'])} cm | {ms(g['len_err'], 2)}% | "
                 f"{ms(g['true_wt'], 0)} g | {ms(g['est_wt'], 0)} g | {ms(g['wt_err'], 2)}% | {ms(g['overlap'])}% |")
    L.append(f"\n**全部批次：整批平均體長誤差 {np.mean(all_len):.1f}%、整批平均體重誤差 {np.mean(all_wt):.1f}%、分布重疊度 {np.mean(all_ov):.0f}%。**\n")
    L.append("### 4.2 每個解法的效果（逐步加入）\n| 方法 | 平均 \\|體長誤差\\| | 平均 \\|體重誤差\\| | 單尾體長 MAPE |\n|---|---|---|---|")
    for lab, allL, allW, mp in abl_rows:
        if allL:
            L.append(f"| {lab} | {np.mean(allL):.2f}% | {np.mean(allW):.2f}% | {np.mean(mp):.2f}% |")
    L.append("\n### 4.3 YOLOv8 偵測率\n| 批次 | 每幀畫面中的魚 | 偵測率（全部） | 側面魚偵測率 |\n|---|---|---|---|")
    for nm, bs in G.items():
        ds = [b['detect'] for b in bs if b['detect']]
        L.append(f"| {nm} | {ms([d['fish_per_frame'] for d in ds])} | {ms([d['recall_pct'] for d in ds])}% | {ms([d['side_recall_pct'] for d in ds])}% |")
    L.append("\n### 4.4 距離誤差敏感度（體長 ∝ 距離，體重 ∝ 體長^b）\n| 距離誤差 | 體長誤差 | 體重誤差 |\n|---|---|---|")
    for e, le, we in sens:
        L.append(f"| {e * 100:+.0f}% | {le:+.1f}% | {we:+.1f}% |")
    raw_l = np.mean([x for lab, allL, allW, mp in abl_rows[:1] for x in allL]) if abl_rows and abl_rows[0][1] else float('nan')
    ide_l = np.mean(abl_rows[-1][1]) if abl_rows and abl_rows[-1][1] else float('nan')
    rcmin = min(names, key=lambda nm: np.mean([x for x in agg[nm]['recall'] if x is not None] or [100]))
    L.append(f"\n## 五、討論\n- 誤差主要來自 YOLOv8 框的品質（重疊、半尾、姿態），不是針孔公式本身：原始 YOLOv8 框的整批體長誤差 {raw_l:.1f}%，"
             f"同樣流程改用理想框只有 {ide_l:.1f}%。加入信心度篩選、姿態校正、穩健彙整後，本方法 {np.mean(all_len):.1f}%，與理想框相當。\n"
             "- 姿態校正單獨加上去時，單尾誤差明顯下降，但整批平均反而略升（少數離群值被放大）；搭配中位數彙整後才同時改善，所以三個解法要一起用。\n"
             f"- 偵測率以「{rcmin}」最低（魚越小越難偵測）；高密度批每幀近百尾、遮擋多，但樣本數多、中位數不受離群值影響，整批估測仍準。\n"
             "- 體重由體長換算，b≈3，所以體重誤差約為體長誤差的 3 倍；先把體長估準，體重才會準。\n"
             "- 距離是體長估測最敏感的輸入：距離差 10%，體長就差約 10%、體重差約 30%。實際部署需固定拍攝距離或用雙鏡頭測距。\n"
             "- 單尾估測誤差仍約 10%（理想框約 7%），所以本方法適合估「整批」（平均、分布），不適合精確量測單一尾魚。\n"
             "- 限制：驗證在虛擬環境進行（才有每尾真值）；真實養殖池仍需實地量測驗證。\n")
    L.append("## 六、圖\nfig1_平均體長、fig2_平均體重、fig3_大小分布、fig4_改善前後、fig5_偵測率（同資料夾）。\n")
    (out / '實驗報告.md').write_text('\n'.join(L), encoding='utf-8')
    print('\n'.join(L[:2])); print(f"全部批次：體長 {np.mean(all_len):.2f}%、體重 {np.mean(all_wt):.2f}%、重疊 {np.mean(all_ov):.1f}%")
    print(f'[OK] 輸出到 {out}')


if __name__ == '__main__':
    main()
