"""混合探單策略回測：築底探單(S6)＋牛初探單(S5)＋主策略(80)，先到先吃 50%，另一個訊號出現就補滿；45 出場；可搭配 MA30 減倉(S1)。
放在 semi_model/research/，python research/hybrid_probe.py（只讀 data/cache，不連網）。輸出到 research/probe_study/ 與 research/hybrid_out/。
規則（H）：
  - 主策略空手時，築底探單(B)、牛初探單(A) 各自照 shadow.py 原條件觸發；第一個觸發的吃 50%。
  - 之後只要『另一個探單』或『主策略分數≥80』出現，就補滿 100%（B 不設停損、A 停損 15%，與 shadow.py 相同）。
  - 主策略分數≥80 之後回到主策略管理：分數<45 全部出清。探單階段（主策略尚未確認）不套 45 出場，否則探單進場時分數本來就<45 會被立刻洗掉。
  - H+MA30：主策略確認後的持有期間，週收盤≤MA30 減到 50%、站回加回全倉（shadow.py 的 _ma30_trim，進場當週不減倉）。
成本、T+1 與主策略完全一致（A.backtest，單邊 10bp）。"""
import os as _os, sys as _sys
from pathlib import Path as _P
_HERE_ = _P(__file__).resolve().parent
_sys.path.insert(0, str(_HERE_.parent)); _os.chdir(_HERE_)
import warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd
import config as C, analytics as A, model as M, shadow as SH, phase as PH
from data_layer import load_all
from signals import build_signals

OUT = _HERE_ / "hybrid_out"; OUT.mkdir(exist_ok=True)
data = load_all(False, False); sox = data.daily["SOX"].dropna()
S = build_signals(data); raw, wd = S.raw, S.wd
core = [k for k in C.CORE if k in raw.columns]
score = M.score_majority(raw, core); e_main = M.exposure_binary(score)
cs = sox.reindex(wd); dd = cs / cs.rolling(52, min_periods=26).max() - 1
t0 = score.first_valid_index(); didx = sox.index
mainv = (e_main.values >= 1)

# ---- 兩個探單（原樣取自 shadow.py），拆成「只在主策略空手時才有」的 50% 部位 ----
a_full, a_log, _ = SH._probe(cs, dd, e_main, raw["D1_breadth"])
b_full, b_log, _ = SH._bottom(cs, dd, e_main)
a_sl = np.where(mainv, 0.0, a_full.values); b_sl = np.where(mainv, 0.0, b_full.values)
s1 = SH._ma30_trim(score, raw["A3_w30"]).values          # 主策略持有期間的 MA30 減倉曝險（1 或 0.5）

mk = lambda v: pd.Series(v, index=wd)
mix = np.minimum(1.0, a_sl + b_sl)
EXP = {
    "買進持有":                     mk(np.ones(len(wd))),
    "主策略 80/45":                 e_main.astype(float),
    "主策略＋MA30減倉":             mk(np.where(mainv, s1, 0.0)),
    "牛初探單→主策略":              mk(np.where(mainv, 1.0, a_sl)),
    "築底探單→主策略":              mk(np.where(mainv, 1.0, b_sl)),
    "混合(築底＋牛初＋主策略)":     mk(np.where(mainv, 1.0, mix)),
    "混合＋MA30減倉":               mk(np.where(mainv, s1, mix)),
}
# 對照：單一探單 + MA30
EXP["牛初探單＋MA30減倉"] = mk(np.where(mainv, s1, a_sl))
EXP["築底探單＋MA30減倉"] = mk(np.where(mainv, s1, b_sl))

def cagr(net):
    net = net.dropna(); y = (net.index[-1] - net.index[0]).days / 365.25
    return float((1 + net).prod() ** (1 / y) - 1) if y > 0.5 else float("nan")

NET = {}; rows = []
for nm, e in EXP.items():
    net, ex = A.backtest(sox, A.weekly_to_daily(e, didx), C.MAIN_COST, start=t0); m = A.metrics(net, ex); NET[nm] = (net, ex)
    last2 = net.loc[net.index[-1] - pd.DateOffset(years=2):]
    rows.append(dict(策略=nm, 年化=m["cagr"], Sharpe=m["sharpe"], 最大回撤=m["mdd"], Calmar=m["calmar"], 在市比例=m["in_mkt"],
                     換手=m["trades"], 年化2005後=cagr(net.loc["2005-01-01":]), 年化2013後=cagr(net.loc["2013-01-01":]),
                     年化2020後=cagr(net.loc["2020-01-01":]), 近2年報酬=float((1 + last2).prod() - 1), 近2年最大回撤=float(((1 + last2).cumprod() / (1 + last2).cumprod().cummax() - 1).min())))
R = pd.DataFrame(rows); b = R.iloc[1]
R["Δ年化(對主策略)"] = R["年化"] - b["年化"]; R["Δ回撤(對主策略)"] = R["最大回撤"] - b["最大回撤"]
R.to_csv(OUT / "hybrid_backtest.csv", index=False, encoding="utf-8-sig")
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
print(R.round(4).to_string(index=False))

# ---- 逐週事件：誰先吃 50%、誰補滿、何時出清 ----
ev = []; prev = 0.0; first = None; Lp = set()
e = EXP["混合(築底＋牛初＋主策略)"].values
for i in range(len(wd)):
    cur = e[i]; t = wd[i]
    L = {n for n, on in (("築底", b_sl[i] > 0), ("牛初", a_sl[i] > 0), ("主策略", bool(mainv[i]))) if on}
    new = L - Lp
    if prev > 0 and mainv[i - 1] and not mainv[i]:
        ev.append((t, "出清", "主策略分數<45", 0.0))
        if cur > 0: ev.append((t, "首單50%", "+".join(sorted(L)), cur)); first = sorted(L)[0]
        prev, Lp = cur, L; continue
    if prev == 0 and cur > 0:
        first = "主策略" if "主策略" in L else sorted(L)[0]
        ev.append((t, "首單50%" if cur < 1 else "全倉(主策略直入)", first, cur))
    elif 0 < prev < 1 and cur >= 1:
        ev.append((t, "補滿100%", "+".join(sorted(new)) or "主策略", cur))
    elif prev > 0 and cur == 0:
        ev.append((t, "出清", "牛初停損且無其他部位", 0.0))
    elif prev > cur > 0:
        ev.append((t, "牛初停損→降為50%", "", cur))
    prev, Lp = cur, L
EV = pd.DataFrame(ev, columns=["週", "事件", "來源", "曝險"]); EV.to_csv(OUT / "hybrid_events.csv", index=False, encoding="utf-8-sig")
print("\n混合策略事件"); print(EV.to_string(index=False))
# 實際走到的『先後配對』：首單 → 補滿來源
pairs = []; fst = None
for t, k, src, cur in ev:
    if k == "首單50%": fst = src
    elif k == "全倉(主策略直入)": pairs.append((t, "主策略直入(無探單)")); fst = None
    elif k == "補滿100%" and fst: pairs.append((t, f"{fst}→{src}")); fst = None
PR = pd.DataFrame(pairs, columns=["補滿/進場週", "配對"]); print("\n先後配對次數"); print(PR.配對.value_counts().to_string())

# ---- 每一輪（連續持有）報酬：混合 vs 主策略 ----
def episodes(nm):
    net, ex = NET[nm]; g = (ex > 0).ne((ex > 0).shift()).cumsum(); out = []
    for _, s in ex.groupby(g):
        if (s > 0).all(): out.append((s.index[0], s.index[-1], float((1 + net.loc[s.index]).prod() - 1), float(s.max())))
    return pd.DataFrame(out, columns=["起", "迄", "報酬", "最大曝險"])
EP = {k: episodes(k) for k in ("主策略 80/45", "混合(築底＋牛初＋主策略)", "混合＋MA30減倉")}
for k, v in EP.items(): v.to_csv(OUT / f"episodes_{k}.csv".replace("/", "-"), index=False, encoding="utf-8-sig")
print("\n混合策略 各輪："); print(EP["混合(築底＋牛初＋主策略)"].round(3).to_string(index=False))
print("\n探單逐筆  牛初:", [(x["entry"], x["exit"], round(x["ret"], 3), x["why"]) for x in a_log])
print("探單逐筆  築底:", [(x["entry"], x["exit"], round(x["ret"], 3), x["why"]) for x in b_log])
print("\n牛初在場週數(主策略空手)", int((a_sl > 0).sum()), "築底在場週數", int((b_sl > 0).sum()), "兩者同時在場週數", int(((a_sl > 0) & (b_sl > 0)).sum()))

# ---- 圖 ----
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
for f in fm.findSystemFonts():
    if "NotoSansCJK" in f: fm.fontManager.addfont(f)
plt.rcParams["font.sans-serif"] = ["Noto Sans CJK TC", "Noto Sans CJK SC"]; plt.rcParams["axes.unicode_minus"] = False
BG = "#FCF8F0"
fwd = A.forward_table(sox, wd, C.HORIZONS)
ph = PH.compute(score, raw, core, sox, wd, e_main, fwd, twii=data.raw_prices.get("TWII"))["wk"]
pdt = pd.to_datetime(ph["dates"]); pst = pd.Series(ph["state"], index=pdt)
PC = {"牛-主升": "#e8a09a", "牛-回檔": "#f4c6c1", "過渡": "#f2e1a8", "震盪": "#dcd9d2", "熊-築底": "#a9cbe0", "熊-下跌": "#a5d6b6"}
cols = {"買進持有": "#9a9a9a", "主策略 80/45": "#d1453b", "主策略＋MA30減倉": "#e08a2e", "混合(築底＋牛初＋主策略)": "#2b6cb0", "混合＋MA30減倉": "#6b3fa0"}

_s1 = EXP["混合＋MA30減倉"].values; MA_EV = []
for i in range(1, len(wd)):
    if mainv[i] and mainv[i - 1]:
        if _s1[i - 1] >= 1 and _s1[i] < 1: MA_EV.append((wd[i], "減倉"))
        elif _s1[i - 1] < 1 and _s1[i] >= 1: MA_EV.append((wd[i], "加回"))
print("MA30 減倉／加回次數:", sum(k == "減倉" for _, k in MA_EV), sum(k == "加回" for _, k in MA_EV), "；近2年:", [(str(t.date()), k) for t, k in MA_EV if t >= wd[-1] - pd.DateOffset(years=2)])

def band(ax, x0, x1):
    s = pst.loc[x0:x1]; 
    if s.empty: return
    ch = (s != s.shift()).cumsum()
    for _, g in s.groupby(ch):
        ax.axvspan(g.index[0], g.index[-1] + pd.Timedelta(days=7), color=PC.get(g.iloc[0], "#eee"), alpha=0.55, lw=0)

def price_panel(x0, fname, title, log=False, x1=None):
    fig, (ax, ax2) = plt.subplots(2, 1, figsize=(15, 8.2), gridspec_kw={"height_ratios": [4, 1]}, sharex=True, facecolor=BG)
    for a in (ax, ax2): a.set_facecolor(BG)
    x1 = pd.Timestamp(x1) if x1 is not None else wd[-1]; band(ax, x0, x1); band(ax2, x0, x1)
    c = cs.loc[x0:x1]; ax.plot(c.index, c.values, color="#111", lw=1.6, label="費半週收盤")
    if log: ax.set_yscale("log")
    ax.set_ylabel("費半"); ax.set_title(title, loc="left", fontsize=14, fontweight="bold")
    # 事件標記
    for t, kind, src, cur in ev:
        if t < pd.Timestamp(x0) or t > x1: continue
        y = cs.loc[t]
        if kind == "首單50%":
            col = "#2b6cb0" if src == "築底" else "#d97706"
            ax.scatter([t], [y], marker="^", s=130, color=col, edgecolor="#111", zorder=5); ax.annotate(f"{src}探單\n50%", (t, y), xytext=(0, -34), textcoords="offset points", ha="center", fontsize=8.5, color=col, fontweight="bold")
        elif kind in ("補滿100%", "全倉(主策略直入)"):
            ax.scatter([t], [y], marker="^", s=130, color="#c62828", edgecolor="#111", zorder=5); ax.annotate(f"{src}→100%", (t, y), xytext=(0, 12), textcoords="offset points", ha="center", fontsize=8.5, color="#c62828", fontweight="bold")
        elif kind == "出清":
            ax.scatter([t], [y], marker="v", s=130, color="#1b7f3b", edgecolor="#111", zorder=5); ax.annotate("出清", (t, y), xytext=(0, 12), textcoords="offset points", ha="center", fontsize=8.5, color="#1b7f3b", fontweight="bold")
    for t, kind in MA_EV:
        if t < pd.Timestamp(x0) or t > x1: continue
        y = cs.loc[t]
        if kind == "減倉": ax.scatter([t], [y], marker="D", s=60, color="#e08a2e", edgecolor="#111", zorder=6); ax.annotate("MA30減", (t, y), xytext=(0, -16), textcoords="offset points", ha="center", fontsize=7.5, color="#b45f06")
        else: ax.scatter([t], [y], marker="D", s=60, color="#fff", edgecolor="#b45f06", zorder=6); ax.annotate("MA30回", (t, y), xytext=(0, 9), textcoords="offset points", ha="center", fontsize=7.5, color="#b45f06")
    # 下方：曝險階梯（混合 vs 混合+MA30 vs 主策略）
    for nm, ls in (("主策略 80/45", ":"), ("混合(築底＋牛初＋主策略)", "-"), ("混合＋MA30減倉", "--")):
        e_ = EXP[nm].loc[x0:x1] * 100; ax2.step(e_.index, e_.values, where="post", color=cols[nm], lw=2 if ls != ":" else 1.4, ls=ls, label=nm)
    ax2.set_ylim(-5, 108); ax2.set_yticks([0, 50, 100]); ax2.set_ylabel("曝險 %"); ax2.legend(loc="upper left", ncol=3, fontsize=9, frameon=False)
    hs = [plt.Rectangle((0, 0), 1, 1, color=v, alpha=.7) for v in PC.values()]; ax.legend(hs, PC.keys(), loc="upper left", ncol=6, fontsize=9, frameon=False)
    for a in (ax, ax2): a.grid(alpha=.25)
    fig.tight_layout(); fig.savefig(OUT / fname, dpi=130, facecolor=BG); plt.close(fig)

price_panel(wd[-1] - pd.DateOffset(years=2), "hybrid_2y.png", "近 2 年：費半＋階段背景＋混合策略進出場（▲首單 50%／▲補滿 100%／▼出清／◆MA30 減倉・加回）")
for y0, y1 in ((2021, 2026), (2015, 2020), (2009, 2014), (2003, 2008), (1997, 2002), (1994, 1996)):
    price_panel(max(pd.Timestamp(f"{y0}-01-01"), wd[0]), f"hybrid_{y0}-{y1}.png", f"{y0}–{y1}：費半（對數軸）＋混合策略進出場（▲首單 50%／▲補滿 100%／▼出清／◆MA30 減倉・加回）", log=True, x1=f"{y1}-12-31")

# 資金曲線 + 回撤（全期、2005 起）
for x0, fn, tt in ((net_start := NET["主策略 80/45"][0].index[0], "equity_full.png", "資金曲線（全期，對數軸）"), (pd.Timestamp("2013-01-01"), "equity_2013.png", "資金曲線（2013 起，對數軸）")):
    fig, (ax, ax2) = plt.subplots(2, 1, figsize=(15, 8), gridspec_kw={"height_ratios": [3, 1]}, sharex=True, facecolor=BG)
    for a in (ax, ax2): a.set_facecolor(BG); a.grid(alpha=.25)
    for nm, cc in cols.items():
        net = NET[nm][0].loc[x0:]; eq = (1 + net).cumprod(); eq = eq / eq.iloc[0]
        ax.plot(eq.index, eq.values, color=cc, lw=2.1 if nm.startswith("混合") else 1.4, label=f"{nm}（年化 {cagr(net)*100:.1f}%，回撤 {((eq/eq.cummax()-1).min())*100:.0f}%）")
        ax2.plot(eq.index, (eq / eq.cummax() - 1) * 100, color=cc, lw=1.1)
    ax.set_yscale("log"); ax.set_title(tt, loc="left", fontsize=14, fontweight="bold"); ax.legend(loc="upper left", fontsize=9.5, frameon=False); ax2.set_ylabel("回撤 %")
    fig.tight_layout(); fig.savefig(OUT / fn, dpi=130, facecolor=BG); plt.close(fig)
print("\n圖已存到", OUT)
