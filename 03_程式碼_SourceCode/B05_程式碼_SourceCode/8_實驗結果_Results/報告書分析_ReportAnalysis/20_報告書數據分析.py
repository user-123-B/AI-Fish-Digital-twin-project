# ============================================================================
# 檔案 File：20_報告書數據分析.py
# 中文：報告書數據重算：從資料庫重新計算報告書引用的數字（可重現）
# English: Recomputes every number quoted in the report from the database (reproducible)
# 執行／位置 Usage：python 8_實驗結果_Results/報告書分析_ReportAnalysis/20_報告書數據分析.py
# ============================================================================
"""
報告書第 5 章補充分析（全部由資料庫重新計算，可重現）
-----------------------------------------------------------
讀取 7_執行資料_Runtime/fish_ecosystem.db 與 2_後端_Backend 的 batch_experiment.py / size_estimator.py，
重算報告書中引用的數字，結果寫到本資料夾的「分析結果.txt」。

執行方式（在 AI_Fish_完整系統 資料夾中）：
    python 8_實驗結果_Results\\報告書分析_ReportAnalysis\\20_報告書數據分析.py

對應報告書段落：
  A. 校正係數、信心度門檻交叉驗證（3.2.3 功能需求、圖 3.x）
  B. 方法①～⑤ 比較、測試組逐批結果、校正組結果（表 5.2～5.5、附錄 C）
  C. 逐尾體長估測驗證 978 尾次（5.2 節）
  D. 低信心度框的誤差（5.4.4）
  E. 依框高寬比分組之「真實 ÷ 估測」比值，校正前後（5.4.4）
  F. 測試組樣本流向與單尾誤差分布（5.4.4）
  G. 黑色／紅色吳郭魚單尾誤差（5.4.9）
  H. 平均數／截尾平均數／中位數彙整比較（5.4.7）
  I. 重複抽樣：樣本數對整批誤差的影響（5.4.8，亂數種子固定為 0）
  J. 以代表體長換算平均體重的低估（Jensen 不等式，5.4.2）
  K. 測試組每幀畫面中的魚數與偵測框數（5.3）
"""
import sys as _sys
try: _sys.stdout.reconfigure(encoding="utf-8")
except Exception: pass
import sys, json, sqlite3, datetime
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]                      # AI_Fish_完整系統
sys.path.insert(0, str(ROOT / '2_後端_Backend'))
try:
    import flask  # noqa: F401  後端模組會 import flask；未安裝時以空模組代替（本程式不需要網頁服務）
except ImportError:
    import types
    _f = types.ModuleType('flask'); _f.jsonify = _f.request = None; sys.modules['flask'] = _f
import batch_experiment as be               # noqa: E402
import size_estimator as se                 # noqa: E402

DB = ROOT / '7_執行資料_Runtime' / 'fish_ecosystem.db'
RUN_ID = '1026_173254'                      # 報告書使用之批次實驗
OUT = HERE / '分析結果.txt'
lines = []
def say(*a):
    s = ' '.join(str(x) for x in a); print(s); lines.append(s)

conn = sqlite3.connect(f'{DB.as_uri()}?mode=ro', uri=True)   # 唯讀開啟
runs = conn.execute("SELECT * FROM batch_runs WHERE run_id=? AND status='done' ORDER BY id", (RUN_ID,)).fetchall()
CAL = [r for r in runs if (r[13] or 1) == 1]
TEST = [r for r in runs if (r[13] or 1) in (2, 3)]
say(f'資料庫：{DB.relative_to(ROOT)}')
say(f'批次實驗 {RUN_ID}：校正組 {len(CAL)} 批、測試組 {len(TEST)} 批')

# ---------------- A. 校正係數（只用校正組）
# 以唯讀複本計算，不寫回資料庫
mem = sqlite3.connect(':memory:'); conn.backup(mem)
corr = be.fit_corr(mem, RUN_ID, reps=(1,))
say('\n[A] 校正組擬合結果')
say(f"  信心度門檻 = {corr['conf_min']}；c0 = {corr['c0']}、c1 = {corr['c1']}、c2 = {corr['c2']}；樣本數 = {corr['n']}；殘差穩健標準差 = {corr['sigma']}")
say('  留一批交叉驗證之整批體長誤差(%)：' + '、'.join(f'{k}: {v}' for k, v in corr['cv_by_conf'].items()))
C = np.array([corr['c0'], corr['c1'], corr['c2']])

# ---------------- B. 方法比較
say('\n[B] 測試組 10 批：各方法之整批平均 |體長誤差|、|體重誤差|、單尾 MAPE（%）（與表3 CSV 若差 0.01 為四捨五入差異）')
names = {'raw': '① 原始', 'conf': '② +信心度篩選', 'pose': '③ +姿態校正', 'yolo_corr': '④ 本方法', 'engine': '⑤ 理想框'}
for m, nm in names.items():
    st = [be.batch_stats(mem, r, m, corr=corr) for r in TEST]
    say(f"  {nm}：{np.mean([abs(o['err']['len_pct']) for o in st]):.2f}、{np.mean([abs(o['err']['wt_pct']) for o in st]):.2f}、{np.mean([o['err']['sample_mape'] for o in st]):.2f}")
say('  測試組逐批（④）：批次, 輪次, 真實體長, 估測體長, 體長誤差%, 真實體重, 估測體重, 體重誤差%, 分布重疊%, 合格樣本')
for r in TEST:
    o = be.batch_stats(mem, r, 'yolo_corr', corr=corr)
    say(f"    {o['name']}, {o['rep']}, {o['true']['mean_len']}, {o['est']['mean_len']}, {o['err']['len_pct']}, {o['true']['mean_wt']}, {o['est']['mean_wt']}, {o['err']['wt_pct']}, {o['err']['overlap_pct']}, {o['n_samples']}")
say('  校正組（附錄 C）：批次, 原始框數, 合格樣本, 真實體長, ①估測, ①誤差%, ④估測, ④誤差%, ④體重誤差%')
for r in CAL:
    a = be.batch_stats(mem, r, 'raw', corr=corr); o = be.batch_stats(mem, r, 'yolo_corr', corr=corr)
    say(f"    {o['name']}, {a['n_samples_raw']}, {o['n_samples']}, {o['true']['mean_len']}, {a['est']['mean_len']}, {a['err']['len_pct']}, {o['est']['mean_len']}, {o['err']['len_pct']}, {o['err']['wt_pct']}")

# ---------------- C. 逐尾驗證 978 尾次（10/21 05 時那一批側面魚引擎投影框估測）
rows = conn.execute("SELECT timestamp, species, length_cm, length_true_cm FROM fish_size WHERE length_true_cm>0 AND source='unity'").fetchall()
TW = datetime.timezone(datetime.timedelta(hours=8))   # 台灣時間
groups = {}
for t, sp, l, tl in rows:
    k = datetime.datetime.fromtimestamp(float(t), TW).strftime('%m-%d %H')
    groups.setdefault(k, []).append((sp, l, tl))
say('\n[C] 逐尾體長估測驗證')
for k, g in groups.items():
    if len(g) == 978:
        L = np.array([x[1] for x in g]); T = np.array([x[2] for x in g]); b = np.array(['black' in (x[0] or '') for x in g]); e = L / T - 1
        say(f'  時段 {k} 時（台灣時間）：{len(g)} 尾次（黑 {b.sum()}、紅 {(~b).sum()}）；MAE {np.mean(abs(L - T)):.2f} cm；MAPE {np.mean(abs(e))*100:.1f}%（黑 {np.mean(abs(e[b]))*100:.1f}%、紅 {np.mean(abs(e[~b]))*100:.1f}%）；±10% 內 {np.mean(abs(e) <= .1)*100:.0f}%；平均偏差 {np.mean(e)*100:+.1f}%')
        bins = [-np.inf, -.15, -.10, -.05, 0, .05, .10, .15, np.inf]
        say('  誤差分布（<-15%, -15~-10, -10~-5, -5~0, 0~5, 5~10, 10~15, >15%）黑：', [int(x) for x in np.histogram(e[b], bins)[0]], ' 紅：', [int(x) for x in np.histogram(e[~b], bins)[0]])

# ---------------- 測試組全部 YOLOv8 樣本
S = []
for r in TEST:
    S += conn.execute("SELECT length_cm, COALESCE(aspect,0), bbox_w, COALESCE(true_cm,0), COALESCE(conf,0), species FROM batch_samples WHERE batch_id=? AND method='yolo'", (r[0],)).fetchall()
L = np.array([s[0] for s in S], float); A = np.array([s[1] for s in S], float); Wd = np.array([s[2] for s in S], float)
T = np.array([s[3] for s in S], float); CF = np.array([s[4] for s in S], float); SP = [se.species_of(s[5] or '') for s in S]
Lc = L * np.clip(np.c_[np.ones(len(A)), A, np.log(np.maximum(Wd, 1))] @ C, 0.5, 2.0)
rg = np.array([se.SPECIES[s]['L_range'] for s in SP])
m1 = CF >= corr['conf_min']; m2 = m1 & (A >= 0.36) & (A <= 0.80); m3 = m2 & (Lc >= rg[:, 0]) & (Lc <= rg[:, 1])

say('\n[D] 依信心度分組之單尾誤差（未校正）：區間, 框數, 平均偏差%, MAPE%')
for lo, hi in [(0.25, 0.4), (0.4, 0.5), (0.5, 0.6), (0.6, 0.7), (0.7, 0.8), (0.8, 1.01)]:
    k = (CF >= lo) & (CF < hi); e = L[k] / T[k] - 1
    say(f'  {lo}～{hi if hi < 1 else 1.0}, {k.sum()}, {np.mean(e)*100:+.1f}, {np.mean(abs(e))*100:.1f}')
e = L[~m1] / T[~m1] - 1
say(f'  信心度 < 0.7 合計 {(~m1).sum()} 框：平均偏差 {np.mean(e)*100:+.1f}%、MAPE {np.mean(abs(e))*100:.1f}%')

say('\n[E] 信心度 ≥ 0.7 之框，依高寬比分組之「真實 ÷ 估測」中位數：校正前 → 校正後')
for lo, hi in [(0, 0.36), (0.36, 0.45), (0.45, 0.55), (0.55, 0.65), (0.65, 0.80), (0.80, 99)]:
    k = m1 & (A >= lo) & (A < hi)
    after = f'{np.median(T[k] / Lc[k]):.2f}' if 0.36 <= lo and hi <= 0.80 else '（不量測）'
    say(f'  {lo}～{hi if hi < 99 else "以上"}：{k.sum()} 框，{np.median(T[k] / L[k]):.2f} → {after}')

say('\n[F] 測試組樣本流向')
say(f'  全部 YOLOv8 框 {len(S)} → 信心度 ≥ 0.7：{m1.sum()}（{m1.mean()*100:.1f}%）→ 高寬比 0.36～0.80：{m2.sum()}（{m2.mean()*100:.1f}%）→ 正常體長範圍：{m3.sum()}（{m3.mean()*100:.1f}%）')
e0 = L[m3] / T[m3] - 1; e1 = Lc[m3] / T[m3] - 1
say(f'  合格樣本校正前：MAPE {np.mean(abs(e0))*100:.1f}%、±10% 內 {np.mean(abs(e0) <= .1)*100:.1f}%')
say(f'  合格樣本校正後：MAPE {np.mean(abs(e1))*100:.1f}%、±10% 內 {np.mean(abs(e1) <= .1)*100:.1f}%、±20% 內 {np.mean(abs(e1) <= .2)*100:.1f}%、誤差中位數 {np.median(e1)*100:+.1f}%')

say('\n[G] 魚種別單尾誤差（校正後合格樣本）')
for sp, zh in (('black', '黑色吳郭魚'), ('white', '紅色吳郭魚')):
    k = m3 & np.array([s == sp for s in SP]); e = Lc[k] / T[k] - 1
    say(f'  {zh}：{k.sum()} 個，MAPE {np.mean(abs(e))*100:.1f}%、平均偏差 {np.mean(e)*100:+.1f}%')

say('\n[H] 彙整方式比較（同一組合格樣本，整批 |體長誤差| %）：批次, 輪次, 樣本數, 平均數, 截尾平均數10%, 中位數')
rng = np.random.default_rng(0); sub = {n: [] for n in (10, 20, 30, 50, 100)}
agg = {'mean': [], 'trim': [], 'median': []}
for r in TEST:
    tl = np.mean([f['true_cm'] for f in json.loads(r[11])])
    arr = np.array([x[:5] for x in be._samples(conn, r[0])], float); sp = [se.species_of(x[5] or '') for x in be._samples(conn, r[0])]
    lc = arr[:, 0] * np.clip(np.c_[np.ones(len(arr)), arr[:, 1], np.log(np.maximum(arr[:, 2], 1))] @ C, 0.5, 2.0)
    g = np.array([se.SPECIES[s]['L_range'] for s in sp])
    k = (arr[:, 4] >= corr['conf_min']) & (arr[:, 1] >= 0.36) & (arr[:, 1] <= 0.80) & (lc >= g[:, 0]) & (lc <= g[:, 1])
    v = lc[k]
    tlr = round(float(tl), 2)   # 與系統相同：真值與估測值先取到小數兩位再算誤差
    em, et, ed = [(round(float(x), 2) / tlr - 1) * 100 for x in (np.mean(v), be._trim_mean(v), np.median(v))]
    agg['mean'].append(abs(round(em, 2))); agg['trim'].append(abs(round(et, 2))); agg['median'].append(abs(round(ed, 2)))   # 與系統相同：每批先取到小數兩位
    say(f'  {r[4]}, {r[13]}, {len(v)}, {em:+.2f}, {et:+.2f}, {ed:+.2f}')
    for n in sub:
        if len(v) >= n:
            sub[n].append(np.mean([abs(np.median(rng.choice(v, n, replace=False)) / tl - 1) * 100 for _ in range(500)]))
say(f"  10 批平均 |誤差|：平均數 {np.mean(agg['mean']):.2f}%、截尾平均數 {np.mean(agg['trim']):.2f}%、中位數 {np.mean(agg['median']):.2f}%")

say('\n[I] 重複抽樣（每批隨機抽 n 個合格樣本取中位數，重複 500 次；只計樣本數足夠之批次）')
for n, v in sub.items():
    say(f'  n = {n}：{len(v)} 批，整批 |體長誤差| 平均 {np.mean(v):.2f}%' if v else f'  n = {n}：無足夠樣本之批次')

say('\n[J] 以平均體長換算體重 vs 逐尾體重平均（測試組真值）：批次, 輪次, 體長變異係數%, 低估%, 理論值 b(b-1)CV²/2')
for r in TEST:
    f = json.loads(r[11]); tl = np.array([x['true_cm'] for x in f]); sp = [se.species_of(x['species']) for x in f]
    tw = np.mean([se.estimate_weight_g(l, s) for l, s in zip(tl, sp)]); mw = np.mean([se.estimate_weight_g(tl.mean(), s) for s in sp])
    cv = tl.std() / tl.mean()
    say(f'  {r[4]}, {r[13]}, {cv*100:.1f}, {(mw/tw-1)*100:+.2f}, {-2.94*1.94/2*cv*cv*100:+.2f}')

say('\n[K] 測試組每批偵測畫面數、每幀平均魚數、每幀平均偵測框數')
for r in TEST:
    fr = conn.execute('SELECT COUNT(*), AVG(n_gt), AVG(n_det) FROM batch_frames WHERE batch_id=?', (r[0],)).fetchone()
    say(f'  {r[4]} 第{r[13]}輪：{fr[0]} 幀、每幀 {fr[1]:.1f} 尾、{fr[2]:.1f} 框')

OUT.write_text('\n'.join(lines), encoding='utf-8')
print(f'\n已寫入 {OUT}')
