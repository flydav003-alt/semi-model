"""事件研究、bootstrap、績效指標、回測引擎。"""
from __future__ import annotations
import numpy as np
import pandas as pd
from scipy import stats as st
import config as C


def forward_table(close: pd.Series, wd, horizons) -> pd.DataFrame:
    """訊號日 wd[i] 收盤產生 → T+1 收盤進場 → h 週後(同樣 +1 日)出場。"""
    c = close.dropna()
    pos = c.index.get_indexer(wd)
    cv, n = c.values, len(c)
    out = {}
    for h in horizons:
        r = np.full(len(wd), np.nan); dd = np.full(len(wd), np.nan)
        for i in range(len(wd) - h):
            a, b = pos[i] + 1, pos[i + h] + 1
            if b < n:
                r[i] = cv[b] / cv[a] - 1
                seg = cv[a:b + 1]
                dd[i] = (seg / np.maximum.accumulate(seg) - 1).min()
        out[f"r{h}"], out[f"dd{h}"] = r, dd
    return pd.DataFrame(out, index=wd)


def _indep(positions, h):
    cnt, last = 0, -10**9
    for p in positions:
        if p - last >= h:
            cnt += 1; last = p
    return cnt


def cond_stats(fwd, mask, h):
    r = fwd[f"r{h}"]
    m = mask.reindex(r.index).fillna(False).astype(bool) & r.notna()
    sel = r[m]
    if len(sel) < 5:
        return None
    ok = r.dropna()
    return dict(n=int(len(sel)), indep=int(_indep(np.flatnonzero(m.values), h)),
                win=float((sel > 0).mean()), mean=float(sel.mean()), median=float(sel.median()),
                std=float(sel.std()), p10=float(sel.quantile(.1)), p90=float(sel.quantile(.9)),
                worst=float(sel.min()), dd_med=float(fwd[f"dd{h}"][m].median()),
                base_win=float((ok > 0).mean()), base_mean=float(ok.mean()), excess=float(sel.mean() - ok.mean()))


def boot_excess(rv, mv, L, B, rng):
    n = len(rv)
    L = max(2, min(L, n))
    nb = int(np.ceil(n / L))
    starts = rng.integers(0, n - L + 1, size=(B, nb))
    idx = (starts[:, :, None] + np.arange(L)).reshape(B, -1)[:, :n]
    R, M = rv[idx], mv[idx]
    cnt = M.sum(1)
    with np.errstate(invalid="ignore", divide="ignore"):
        diff = (R * M).sum(1) / cnt - R.mean(1)
    return diff[cnt > 0]


def split_excess(fwd, mask, h=12):
    out = {}
    for k, (a, b) in C.SPLITS.items():
        f = fwd.loc[a:b]
        r = f[f"r{h}"].dropna()
        m = mask.reindex(r.index).fillna(False).astype(bool)
        out[k] = float(r[m].mean() - r.mean()) if m.sum() >= 5 else None
    return out


def event_study(fwd, mask, rng):
    res = {"h": {}}
    for h in C.HORIZONS:
        s = cond_stats(fwd, mask, h)
        if s:
            res["h"][str(h)] = s
    if "12" not in res["h"]:
        return None
    r = fwd["r12"].dropna()
    m = mask.reindex(r.index).fillna(False).astype(bool)
    d = boot_excess(r.values, m.values, 12, C.N_BOOT, rng)
    ex = res["h"]["12"]["excess"]
    p = float(np.mean(d <= 0) if ex > 0 else np.mean(d >= 0)) if len(d) else 1.0
    res.update(p=p, ci12=[float(np.quantile(d, .05)), float(np.quantile(d, .95))] if len(d) else None,
               splits=split_excess(fwd, mask), n_obs=res["h"]["12"]["n"], n_indep=res["h"]["12"]["indep"], excess12=ex)
    return res


def verdict(res, n_trials):
    ex = res["excess12"]
    sp = [v for v in res["splits"].values() if v is not None]
    consistent = len(sp) >= 2 and all(np.sign(v) == np.sign(ex) for v in sp)
    padj = min(1.0, res["p"] * n_trials)
    res["p_adj"] = padj
    res["consistent"] = bool(consistent)
    h12 = res["h"]["12"]
    if padj < 0.10 and consistent:
        v = "通過" if ex > 0 else "顯著反向"
    elif res["p"] < 0.05 and consistent:
        v = "弱通過(未過多重檢定)" if ex > 0 else "弱反向"
    else:
        v = "未通過"
    res["verdict"] = v
    res["flag"] = "勝率高於基準但期望值未優於基準" if (h12["win"] - h12["base_win"] > 0.03 and ex <= 0) else ""
    return res


# ---------- 回測 ----------
def metrics(net: pd.Series, e: pd.Series):
    net = net.dropna()
    if len(net) < 50:
        return None
    eq = (1 + net).cumprod()
    yrs = len(net) / 252
    cagr = eq.iloc[-1] ** (1 / yrs) - 1
    vol = net.std() * np.sqrt(252)
    dn = net[net < 0].std() * np.sqrt(252)
    mdd = (eq / eq.cummax() - 1).min()
    grp = (e > 0).ne((e > 0).shift()).cumsum()
    eps = [(1 + net[g.index]).prod() - 1 for _, g in e.groupby(grp) if (g > 0).all()]
    eps = np.array(eps) if eps else np.array([])
    pf = (eps[eps > 0].sum() / -eps[eps < 0].sum()) if (eps < 0).any() and (eps > 0).any() else None
    return dict(cagr=float(cagr), vol=float(vol), sharpe=float(net.mean() / net.std() * np.sqrt(252)) if net.std() > 0 else None,
                sortino=float(net.mean() * 252 / dn) if dn and dn > 0 else None, mdd=float(mdd),
                calmar=float(cagr / -mdd) if mdd < 0 else None, in_mkt=float((e > 0).mean()),
                trades=int((e.diff().abs() > 1e-9).sum()), ep_n=int(len(eps)),
                ep_win=float((eps > 0).mean()) if len(eps) else None, pf=float(pf) if pf else None,
                expectancy=float(eps.mean()) if len(eps) else None, total=float(eq.iloc[-1] - 1))


def backtest(close: pd.Series, expo_daily: pd.Series, cost_bps: float, lev=1.0, fee=0.0, start=None, lag=None):
    """expo_daily 為「決策日」的目標曝險（日頻、已 ffill）。
    lag=C.EXEC_LAG（預設 2）：決策日收盤出訊號 → 下一交易日收盤成交 → 從再下一日起賺報酬（真 T+1）。
    （舊版 lag=1 等於用訊號日收盤成交，略樂觀。）"""
    lag = C.EXEC_LAG if lag is None else lag
    close = close.dropna()
    r = (close.pct_change().fillna(0) * lev - (fee / 252 if lev > 1 else 0)).clip(lower=-0.99)
    e = expo_daily.reindex(close.index, method="ffill").shift(lag).fillna(0.0)
    if start is not None:
        r, e = r.loc[start:], e.loc[start:]
    net = e * r - e.diff().abs().fillna(0) * cost_bps / 1e4
    return net, e


def weekly_to_daily(expo_w, index):
    return expo_w.reindex(index, method="ffill")


def dsr(sr_daily, trial_srs, T, skew, kurt):
    """簡易 Deflated Sharpe（Bailey & López de Prado）。"""
    N = max(2, len(trial_srs))
    V = np.var(trial_srs) if len(trial_srs) > 1 else 0.0
    g = 0.5772156649
    sr0 = np.sqrt(V) * ((1 - g) * st.norm.ppf(1 - 1 / N) + g * st.norm.ppf(1 - 1 / (N * np.e)))
    den = np.sqrt(max(1e-12, 1 - skew * sr_daily + (kurt - 1) / 4 * sr_daily ** 2))
    return float(st.norm.cdf((sr_daily - sr0) * np.sqrt(T - 1) / den))


def clean(o):
    """轉成可 JSON 序列化（NaN/inf → None）。"""
    import math
    if isinstance(o, dict):
        return {str(k): clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, (np.floating, float)):
        return None if (math.isnan(o) or math.isinf(o)) else float(o)
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.bool_):
        return bool(o)
    if isinstance(o, pd.Timestamp):
        return str(o.date())
    return o
