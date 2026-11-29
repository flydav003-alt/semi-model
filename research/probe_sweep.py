"""牛初探單參數掃描。用法：放在 semi_model/research/，python research/probe_sweep.py（只讀 data/cache，不連網）。
輸出 probe_study/sweep_grid.csv、sweep_stop_size.csv、sweep_summary.txt。
注意：這是『看過歷史後再掃』，只能看穩健度（高原/孤島），不能當樣本外證據。"""
# --- 核心模組（config、shadow…）在上一層；工作目錄固定在本資料夾，所以從哪裡執行都可以 ---
import os as _os, sys as _sys
from pathlib import Path as _P
_HERE_ = _P(__file__).resolve().parent
_sys.path.insert(0, str(_HERE_.parent)); _os.chdir(_HERE_)
import sys, warnings, itertools
warnings.filterwarnings("ignore")
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import numpy as np, pandas as pd
import config as C, analytics as A, model as M, shadow as SH
from data_layer import load_all
from signals import build_signals

data = load_all(False, False)
sox = data.daily["SOX"].dropna()
S = build_signals(data); raw, wd = S.raw, S.wd
core = [k for k in C.CORE if k in raw.columns]
score = M.score_majority(raw, core)
e_main = M.exposure_binary(score)
t0 = score.first_valid_index()
cs = sox.reindex(wd)
dd = cs / cs.rolling(52, min_periods=26).max() - 1
br = raw["D1_breadth"]
idx = sox.index

def perf(e):
    net, ex = A.backtest(sox, A.weekly_to_daily(e, idx), C.MAIN_COST, start=t0)
    m = A.metrics(net, ex)
    def cagr(n):
        n = n.dropna()
        return float((1 + n).prod() ** (252 / len(n)) - 1) if len(n) > 250 else np.nan
    return dict(cagr=m["cagr"], sharpe=m["sharpe"], mdd=m["mdd"], c13=cagr(net.loc["2013-01-01":]), c05=cagr(net.loc["2005-01-01":]))

def episodes(log):
    """同週停損後重新觸發算同一事件"""
    ep = []
    for x in log:
        if ep and x["entry"] == ep[-1]["exit"] and ep[-1]["why"] == "停損":
            ep[-1]["exit"] = x["exit"]; ep[-1]["why"] = x["why"]
            ep[-1]["ret"] = (1 + ep[-1]["ret"]) * (1 + x["ret"]) - 1   # 近似：連乘
        else:
            ep.append(dict(x))
    return ep

base = perf(e_main)
print("主策略:", {k: round(v, 4) for k, v in base.items()})

def run(P):
    s5, log, _ = SH._probe(cs, dd, e_main, br, P)
    ep = episodes(log)
    r = [x["ret"] for x in ep]
    p = perf(s5)
    return dict(n_ep=len(ep), n_trade=len(log), win=(np.mean([x > 0 for x in r]) if r else np.nan),
                mean_ret=(np.mean(r) if r else np.nan), n_post13=sum(1 for x in ep if x["entry"] >= "2013-01-01"),
                stops=sum(1 for x in log if x["why"] == "停損"), **p,
                d_cagr=p["cagr"] - base["cagr"], d_mdd=p["mdd"] - base["mdd"], d_c13=p["c13"] - base["c13"])

B = dict(SH.PROBE)
grid = []
for thr, lag, deep, ddm in itertools.product([0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.45], [4, 8, 12],
                                              [-0.20, -0.25, -0.30, -0.35], [-0.10, -0.15, -0.20]):
    P = dict(B, thr=thr, lag=lag, deep=deep, dd_min=ddm)
    grid.append(dict(thr=thr, lag=lag, deep=deep, dd_min=ddm, **run(P)))
G = pd.DataFrame(grid)
G.to_csv(HERE / "probe_study" / "sweep_grid.csv", index=False, encoding="utf-8-sig")

ss = []
for stop, size in itertools.product([0.08, 0.10, 0.12, 0.15, 0.20, 9.9], [0.25, 0.5, 0.75]):
    ss.append(dict(stop=("無" if stop > 1 else stop), size=size, **run(dict(B, stop=stop, size=size))))
SS = pd.DataFrame(ss)
SS.to_csv(HERE / "probe_study" / "sweep_stop_size.csv", index=False, encoding="utf-8-sig")

pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
out = []
def P_(s): out.append(s); print(s)
P_(f"主策略 年化{base['cagr']:.1%} Sharpe{base['sharpe']:.2f} 回撤{base['mdd']:.1%} 2013後年化{base['c13']:.1%}")
cur = G[(G.thr == .35) & (G.lag == 8) & (G.deep == -.30) & (G.dd_min == -.15)].iloc[0]
P_(f"\n目前參數: 事件{cur.n_ep} 勝率{cur.win:.0%} 年化{cur.cagr:.1%}(Δ{cur.d_cagr:+.1%}) 回撤{cur.mdd:.1%}(Δ{cur.d_mdd:+.1%}) 2013後Δ{cur.d_c13:+.1%}")
P_(f"\n網格 {len(G)} 組：年化優於主策略 {int((G.d_cagr>0).sum())} 組；回撤較淺 {int((G.d_mdd>0).sum())} 組；兩者皆是 {int(((G.d_cagr>0)&(G.d_mdd>0)).sum())} 組；2013後年化優於主策略 {int((G.d_c13>0).sum())} 組")
P_(f"事件數中位 {G.n_ep.median():.0f}（範圍 {G.n_ep.min()}~{G.n_ep.max()}）；勝率中位 {G.win.median():.0%}")
P_(f"目前參數在年化排名 {int((G.cagr>cur.cagr).sum())+1}/{len(G)}")
for col in ("thr", "lag", "deep", "dd_min"):
    t = G.groupby(col).agg(組數=("n_ep", "size"), 事件=("n_ep", "median"), 勝率=("win", "median"), d年化=("d_cagr", "median"), d回撤=("d_mdd", "median"), d年化13後=("d_c13", "median"), 優於主策略=("d_cagr", lambda x: (x > 0).mean()))
    P_(f"\n--- 依 {col} 分組（其餘參數取全部組合的中位數）---\n" + t.round(4).to_string())
P_("\n--- 停損 × 倉位（其餘用目前參數）---\n" + SS.round(4)[["stop", "size", "n_ep", "stops", "win", "cagr", "mdd", "d_cagr", "d_mdd", "d_c13"]].to_string(index=False))
P_("\n--- 年化最高前 8 組 ---\n" + G.sort_values("cagr", ascending=False).head(8)[["thr", "lag", "deep", "dd_min", "n_ep", "win", "cagr", "mdd", "d_c13"]].round(4).to_string(index=False))
P_("\n--- 事件數 ≥15 的組合（放寬後）---\n" + G[G.n_ep >= 15].sort_values("cagr", ascending=False).head(10)[["thr", "lag", "deep", "dd_min", "n_ep", "win", "mean_ret", "cagr", "mdd", "d_cagr", "d_c13"]].round(4).to_string(index=False))
(HERE / "probe_study" / "sweep_summary.txt").write_text("\n".join(out), encoding="utf-8")
