"""主策略「持有中先剪倉」回測：① MA30 出場 與 ③ 持有中非主升減碼，任一先到就剪倉，剩下的等分數<出場線才出清。
放在 semi_model/research/，python research/trim_study.py（只讀 data/cache，不連網）。結果寫到 probe_study/trim_study.csv 與 trim_study_result.txt。
規則：空手時分數≥80 進場全倉；持有中每週檢查——分數<出場線→全出；否則若(剪倉條件成立)且目前全倉→剪到 (1-cut)；
再加碼(readd)：none=剪倉後一路等到出清／再進場；clear=剪倉條件解除就加回全倉；s80=分數再≥80才加回。
entry_gate=1：進場當週若剪倉條件已成立，直接以 (1-cut) 進場（同 S3 的作法）。成本、T+1 與主策略一致（A.backtest）。"""
# --- 核心模組（config、shadow…）在上一層；工作目錄固定在本資料夾，所以從哪裡執行都可以 ---
import os as _os, sys as _sys
from pathlib import Path as _P
_HERE_ = _P(__file__).resolve().parent
_sys.path.insert(0, str(_HERE_.parent)); _os.chdir(_HERE_)
import sys, warnings, itertools, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
warnings.filterwarnings("ignore"); sys.path.insert(0, str(HERE))
import numpy as np, pandas as pd
import config as C, analytics as A, model as M
from data_layer import load_all
from signals import build_signals

data = load_all(False, False); sox = data.daily["SOX"].dropna()
S = build_signals(data); raw, wd = S.raw, S.wd
core = [k for k in C.CORE if k in raw.columns]
score = M.score_majority(raw, core); e_main = M.exposure_binary(score)
cs = sox.reindex(wd); dd = (cs / cs.rolling(52, min_periods=26).max() - 1).values
w30 = raw["A3_w30"].values; sv = score.values; idx = score.index
t0 = score.first_valid_index(); didx = sox.index
ENT = C.STRAT_ENTRY

def trig_fn(kind, p):
    w = np.nan_to_num(w30, nan=0.0); d = np.nan_to_num(dd, nan=0.0); s = np.nan_to_num(sv, nan=100.0)
    t1 = lambda thr: (w < 0) & (s < thr)                       # ① MA30 出場（原條件：週收盤跌破MA30 且 分數<thr）
    t3 = lambda dth, ma=True: (d <= dth) | ((w <= 0) if ma else False)   # ③ 距52週高點≤dth 或 週收盤跌破MA30
    if kind == "T1": return t1(p)
    if kind == "T3": return t3(p)
    if kind == "T3dd": return t3(p, ma=False)
    if kind == "MA": return (w <= 0)
    if kind == "OR": return t1(55) | t3(-0.10)
    if kind == "AND": return t1(55) & t3(-0.10)
    raise ValueError(kind)

def run(trig, cut, readd, exit_thr, gate):
    lv, out = 0.0, []
    for i, s in enumerate(sv):
        if np.isnan(s): lv = 0.0
        elif lv == 0.0:
            if s >= ENT - 1e-9: lv = (1 - cut) if (gate and trig[i] and cut < 1) else 1.0
        else:
            if s < exit_thr - 1e-9: lv = 0.0
            elif lv == 1.0 and trig[i]: lv = 1 - cut
            elif lv < 1.0:
                if readd == "clear" and not trig[i]: lv = 1.0
                elif readd == "s80" and s >= ENT - 1e-9: lv = 1.0
        out.append(lv)
    return pd.Series(out, index=idx)

def cagr(net):
    net = net.dropna(); y = (net.index[-1] - net.index[0]).days / 365.25
    return float((1 + net).prod() ** (1 / y) - 1) if y > 0 and len(net) else float("nan")

def perf(e):
    net, ex = A.backtest(sox, A.weekly_to_daily(e, didx), C.MAIN_COST, start=t0)
    m = A.metrics(net, ex)
    return dict(cagr=m["cagr"], sharpe=m["sharpe"], mdd=m["mdd"], in_mkt=m["in_mkt"], trades=m["trades"],
                since05=cagr(net.loc["2005-01-01":]), since13=cagr(net.loc["2013-01-01":]), oos20=cagr(net.loc["2020-01-01":]))

base = perf(e_main); bh = perf(pd.Series(1.0, index=idx))
trigs = [("T1 MA30出場(<55)", "T1", 55), ("T1(<50)", "T1", 50), ("T1(<60)", "T1", 60), ("T1(<65)", "T1", 65),
         ("T3 減碼(dd-10%或破MA30)", "T3", -0.10), ("T3 dd-5%", "T3", -0.05), ("T3 dd-15%", "T3", -0.15), ("T3 dd-20%", "T3", -0.20),
         ("T3 只看dd-10%", "T3dd", -0.10), ("T3 只看dd-15%", "T3dd", -0.15), ("只看破MA30", "MA", 0),
         ("①或③任一(OR)", "OR", 0), ("①且③同時(AND)", "AND", 0)]
rows = []; t = time.time()
for (nm, k, p), cut, readd, ex, gate in itertools.product(trigs, (0.25, 0.5, 0.75, 1.0), ("none", "clear", "s80"), (40, 45, 50), (0, 1)):
    if cut == 1.0 and (readd != "none" or gate): continue     # 全出場：沒有再加碼／進場減碼的問題
    r = perf(run(trig_fn(k, p), cut, readd, ex, gate)); rows.append(dict(條件=nm, 剪倉=cut, 再加碼=readd, 出場線=ex, 進場減碼=gate, **r))
R = pd.DataFrame(rows)
R["d年化"] = R.cagr - base["cagr"]; R["d回撤"] = R.mdd - base["mdd"]
R.to_csv(HERE / "probe_study" / "trim_study.csv", index=False, encoding="utf-8-sig")
f = lambda d: f"年化 {d['cagr']*100:.1f}%｜Sharpe {d['sharpe']:.2f}｜回撤 {d['mdd']*100:.1f}%｜2005起 {d['since05']*100:.1f}%｜2013起 {d['since13']*100:.1f}%｜2020起 {d['oos20']*100:.1f}%｜換手 {d['trades']}"
L = ["組合數 %d，耗時 %.0fs" % (len(R), time.time() - t), "主策略(80/45)  " + f(base), "買進持有        " + f(bh), ""]
cols = ["條件", "剪倉", "再加碼", "出場線", "進場減碼", "cagr", "sharpe", "mdd", "since05", "since13", "oos20", "trades", "d年化", "d回撤"]
show = lambda D: D[cols].round(4).to_string(index=False)
L += ["=== 年化最高前 25 ===", show(R.sort_values("cagr", ascending=False).head(25)), "",
      "=== 使用者指定版本：剪50%、剩下等45分、無再加碼、不做進場減碼 ===", show(R[(R.剪倉 == .5) & (R.再加碼 == "none") & (R.出場線 == 45) & (R.進場減碼 == 0)].sort_values("cagr", ascending=False)), "",
      "=== 同上但再加碼=clear（條件解除就加回）===", show(R[(R.剪倉 == .5) & (R.再加碼 == "clear") & (R.出場線 == 45) & (R.進場減碼 == 0)].sort_values("cagr", ascending=False)), "",
      "=== 同上但再加碼=s80（分數再≥80才加回）===", show(R[(R.剪倉 == .5) & (R.再加碼 == "s80") & (R.出場線 == 45) & (R.進場減碼 == 0)].sort_values("cagr", ascending=False)), "",
      "=== 各因子平均年化（看哪個設定普遍有效）===",
      "剪倉比例\n" + R.groupby("剪倉").cagr.agg(["mean", "max", "count"]).round(4).to_string(),
      "再加碼\n" + R.groupby("再加碼").cagr.agg(["mean", "max", "count"]).round(4).to_string(),
      "出場線\n" + R.groupby("出場線").cagr.agg(["mean", "max", "count"]).round(4).to_string(),
      "進場減碼\n" + R.groupby("進場減碼").cagr.agg(["mean", "max", "count"]).round(4).to_string(),
      "條件\n" + R.groupby("條件").cagr.agg(["mean", "max", "count"]).round(4).to_string(),
      f"\n比主策略年化高的組合比例：{(R.d年化 > 0).mean()*100:.0f}%；同時回撤更淺：{((R.d年化 > 0) & (R.d回撤 > 0)).mean()*100:.0f}%；中位數年化差 {R.d年化.median()*100:+.2f} 個百分點"]
(HERE / "probe_study" / "trim_study_result.txt").write_text("\n".join(L), encoding="utf-8"); print("\n".join(L))
