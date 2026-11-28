"""分數五等分、MA10 基準對照、增量檢驗。

設計重點（避免自欺）：
- 五等分用「只看過去」的擴張百分位（第 t 週的分數只和 t 週以前的分數比），沒有前視。
- 信賴區間用 moving-block bootstrap（區塊長 = 預測週數 h），處理報酬重疊。
- 方向事先固定：高分組 > 低分組、站上 MA10 > 跌破 MA10；p 值 = 差距 <= 0 的 bootstrap 比例（單尾）。
- 不為了好看調整任何參數。
"""
from __future__ import annotations
import numpy as np
import pandas as pd
from scipy.stats import rankdata
import config as C
import analytics as A

K = 5
MIN_HIST = 104     # 至少累積 2 年分數才開始分組


def expanding_pct(score: pd.Series) -> pd.Series:
    v = score.values
    out = np.full(len(v), np.nan)
    hist = []
    for i, x in enumerate(v):
        if np.isnan(x):
            continue
        hist.append(x)
        if len(hist) >= MIN_HIST:
            h = np.asarray(hist)
            out[i] = ((h < x).sum() + 0.5 * (h == x).sum()) / len(h)
    return pd.Series(out, index=score.index)


def _boot(r, lab, k, L, B, rng, ranks=None):
    n = len(r)
    L = max(2, min(L, n))
    nb = int(np.ceil(n / L))
    starts = rng.integers(0, n - L + 1, size=(B, nb))
    idx = (starts[:, :, None] + np.arange(L)).reshape(B, -1)[:, :n]
    R, Lb = r[idx], lab[idx]
    means = np.full((B, k), np.nan)
    for q in range(k):
        m = (Lb == q)
        c = m.sum(1)
        with np.errstate(invalid="ignore", divide="ignore"):
            means[:, q] = np.where(c > 0, (R * m).sum(1) / c, np.nan)
    ic = None
    if ranks is not None:
        X, Y = ranks[0][idx], ranks[1][idx]
        X = X - X.mean(1, keepdims=True)
        Y = Y - Y.mean(1, keepdims=True)
        with np.errstate(invalid="ignore", divide="ignore"):
            ic = (X * Y).sum(1) / np.sqrt((X ** 2).sum(1) * (Y ** 2).sum(1))
    return means, ic


def _ci(x):
    x = x[~np.isnan(x)]
    return [float(np.quantile(x, .05)), float(np.quantile(x, .95))] if len(x) else None


def _p_pos(x):
    """單尾：差距 <= 0 的比例（方向事先固定為「應為正」）。"""
    x = x[~np.isnan(x)]
    return float(np.mean(x <= 0)) if len(x) else None


def _grp(r, lab, q, h, mb):
    m = lab == q
    sel = r[m]
    if len(sel) < 5:
        return dict(n=int(len(sel)), indep=0, mean=None, median=None, win=None, p10=None, ci=None)
    return dict(n=int(len(sel)), indep=int(A._indep(np.flatnonzero(m), h)), mean=float(sel.mean()),
                median=float(np.median(sel)), win=float((sel > 0).mean()), p10=float(np.quantile(sel, .1)),
                ci=_ci(mb[:, q]))


def _diff(mb, a, b, point):
    d = mb[:, a] - mb[:, b]
    return dict(diff=point, ci=_ci(d), p=_p_pos(d))


def _split_rows(d, lab_col, hi, lo, h, splits):
    out = {}
    for k, (a, b) in splits.items():
        x = d.loc[a:b]
        if x.empty:
            out[k] = None; continue
        mh, ml = x.loc[x[lab_col] == hi, "r"], x.loc[x[lab_col] == lo, "r"]
        out[k] = (dict(hi=float(mh.mean()), lo=float(ml.mean()), diff=float(mh.mean() - ml.mean()),
                       n_hi=int(len(mh)), n_lo=int(len(ml))) if len(mh) >= 8 and len(ml) >= 8 else None)
    return out


def evaluate(score: pd.Series, raw: pd.DataFrame, fwd: pd.DataFrame, seed: int = C.SEED + 1, B: int = C.N_BOOT, splits=None):
    splits = splits or C.SPLITS
    rng = np.random.default_rng(seed)
    pct = expanding_pct(score)
    ma = (raw["A1_m10"] > 0).astype(float).where(raw["A1_m10"].notna())
    out = dict(k=K, min_hist=MIN_HIST, by_h={}, main_h=12)
    first = pct.first_valid_index()
    out["start"] = str(first.date()) if first is not None else None
    out["n_weeks_score"] = int(score.notna().sum())

    for h in C.HORIZONS:
        d = pd.concat([pct.rename("p"), ma.rename("ma"), fwd[f"r{h}"].rename("r")], axis=1).dropna(subset=["p", "r"])
        if len(d) < 200:
            continue
        rv = d["r"].values
        lab = np.minimum((d["p"].values * K).astype(int), K - 1)
        rk = (rankdata(d["p"].values), rankdata(rv))
        mb, icb = _boot(rv, lab, K, h, B, rng, rk)
        ic = float(np.corrcoef(*rk)[0, 1])
        gs = [_grp(rv, lab, q, h, mb) for q in range(K)]
        means = [g["mean"] for g in gs if g["mean"] is not None]
        d["q"] = lab
        spread = _diff(mb, K - 1, 0, (gs[K - 1]["mean"] - gs[0]["mean"]) if gs[0]["mean"] is not None and gs[K - 1]["mean"] is not None else None)
        e = dict(groups=gs, spread=spread, ic=ic, ic_ci=_ci(icb), ic_p=_p_pos(icb),
                 monotonic=bool(len(means) == K and all(b >= a for a, b in zip(means, means[1:]))),
                 splits=_split_rows(d, "q", K - 1, 0, h, splits), n=int(len(d)), base_mean=float(rv.mean()), base_win=float((rv > 0).mean()))

        # ---- MA10 基準：站上 vs 跌破 ----
        dm = d.dropna(subset=["ma"])
        rm, lm = dm["r"].values, dm["ma"].values.astype(int)
        mbm, _ = _boot(rm, lm, 2, h, B, rng)
        gm = [_grp(rm, lm, q, h, mbm) for q in (0, 1)]
        dm = dm.assign(l=lm)
        e["ma10"] = dict(off=gm[0], on=gm[1],
                         spread=_diff(mbm, 1, 0, (gm[1]["mean"] - gm[0]["mean"]) if gm[0]["mean"] is not None and gm[1]["mean"] is not None else None),
                         splits=_split_rows(dm.rename(columns={"l": "lab"}), "lab", 1, 0, h, splits), n=int(len(dm)))

        # ---- 增量：控制 MA10 後，高分 vs 低分是否仍有差 ----
        pm = dm["p"].values
        l4 = lm * 2 + (pm >= 0.5).astype(int)          # 0 跌破&低分 1 跌破&高分 2 站上&低分 3 站上&高分
        mb4, _ = _boot(rm, l4, 4, h, B, rng)
        g4 = [_grp(rm, l4, q, h, mb4) for q in range(4)]
        def dd(a, b):
            if g4[a]["mean"] is None or g4[b]["mean"] is None:
                return dict(diff=None, ci=None, p=None)
            return _diff(mb4, a, b, g4[a]["mean"] - g4[b]["mean"])
        e["incremental"] = dict(groups=g4, off=dd(1, 0), on=dd(3, 2),
                                agree=float(((pm >= 0.5).astype(int) == lm).mean()),
                                rank_corr=float(np.corrcoef(rankdata(pm), rankdata(raw["A1_m10"].reindex(dm.index).values))[0, 1]))
        out["by_h"][str(h)] = e
    out["verdict"] = _verdict(out)
    return out


def _sig(x):
    return x is not None and x.get("ci") is not None and (x["ci"][0] > 0 or x["ci"][1] < 0)


def _verdict(o):
    e = o["by_h"].get("12")
    if not e:
        return []
    v = []
    sp, ic = e["spread"], e["ic"]
    if sp["diff"] is None:
        return ["樣本不足，無法判斷"]
    ci = sp["ci"]
    if ci and ci[0] > 0:
        v.append(f"高分組(Q5)比低分組(Q1)的12週平均報酬高 {sp['diff']*100:.1f}%，90%CI 不含 0：有分辨力的證據（但這是看過歷史後的單一檢定，未計入歷來試過的訊號、參數與方案選擇，不等於樣本外）。")
    elif ci and ci[1] < 0:
        v.append(f"高分組(Q5)比低分組(Q1)低 {abs(sp['diff'])*100:.1f}%，90%CI 不含 0：方向反了。")
    else:
        v.append(f"高分組(Q5)比低分組(Q1)的12週平均報酬差 {sp['diff']*100:+.1f}%，但 90%CI 含 0：不能排除只是運氣。")
    v.append("五等分報酬" + ("依序遞增（單調）。" if e["monotonic"] else "沒有依序遞增（不單調）。"))
    inc = e["incremental"]
    ma = e["ma10"]["spread"]
    if ma["diff"] is not None:
        v.append(f"簡單基準：站上月MA10 減 跌破月MA10 的12週平均報酬差 {ma['diff']*100:+.1f}%（90%CI {ma['ci'][0]*100:+.1f}% ～ {ma['ci'][1]*100:+.1f}%）。")
    add = [x for x in (inc["off"], inc["on"]) if x["diff"] is not None]
    if add:
        if any(_sig(x) and x["diff"] > 0 for x in add):
            v.append("控制月MA10後，分數仍有額外資訊（至少一邊的高低分差距，90%CI 不含 0）。")
        else:
            v.append("控制月MA10後，高分與低分沒有顯著差距：分數沒有比月MA10多提供「可確認」的資訊（分組後樣本小，也不能證明完全沒有）。")
    return v
