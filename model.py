"""Phase 3：分數方案、分級、曝險、四燈號。"""
from __future__ import annotations
import numpy as np
import pandas as pd
import config as C

MIN_SIGNALS = 5


def zscores(raw: pd.DataFrame) -> pd.DataFrame:
    std = raw.expanding(min_periods=104).std()
    return (raw / std).clip(-2, 2)


def _z_to_score(m, cnt):
    return ((m + 2) / 4 * 100).where(cnt >= MIN_SIGNALS)


def score_majority(raw, cols):
    b = (raw[cols] > 0).astype(float).where(raw[cols].notna())
    return (b.mean(axis=1) * 100).where(b.notna().sum(axis=1) >= MIN_SIGNALS)


def score_zeq(raw, cols):
    z = zscores(raw[cols])
    return _z_to_score(z.mean(axis=1), z.notna().sum(axis=1))


def score_ai(raw):
    cols = [k for k in C.AI_WEIGHTS if k in raw.columns]
    w = pd.Series({k: C.AI_WEIGHTS[k] for k in cols})
    b = (raw[cols] > 0).astype(float).where(raw[cols].notna())
    num = (b * w).sum(axis=1, min_count=1)
    den = (b.notna() * w).sum(axis=1)
    return (num / den * 100).where(b.notna().sum(axis=1) >= 4)


def score_fitted(raw, cols, fwd12, embargo_weeks=26):
    """Walk-forward：每年以「年初前 26 週」之前的資料算各訊號 IC，正 IC 成為權重。"""
    z = zscores(raw[cols])
    out = pd.Series(np.nan, index=raw.index)
    wlog = {}
    for y in sorted(set(raw.index.year)):
        cut = pd.Timestamp(f"{y}-01-01") - pd.Timedelta(weeks=embargo_weeks)
        tr = raw.index < cut
        yr = raw.index.year == y
        if not yr.any():
            continue
        w = pd.Series(1.0, index=cols)
        if tr.sum() >= 200:
            ic = z[tr].corrwith(fwd12[tr], method="spearman").fillna(0).clip(lower=0)
            if ic.sum() > 0:
                w = ic
        w = w / w.sum()
        wlog[y] = {k: float(v) for k, v in w.items()}
        zz = z[yr]
        num = (zz * w).sum(axis=1, min_count=1)
        den = (zz.notna() * w).sum(axis=1)
        out.loc[zz.index] = _z_to_score((num / den), zz.notna().sum(axis=1))
    return out, wlog


def grade_of(score):
    if score is None or pd.isna(score):
        return None
    for lo, lab, stars, col in C.GRADES:
        if score >= lo:
            return dict(label=lab, stars=stars, color=col, lo=lo)
    return None


def grade_series(score):
    return score.map(lambda s: grade_of(s)["label"] if grade_of(s) else None)


def exposure_from_score(score: pd.Series, h=C.HYSTERESIS):
    lv, out = None, []
    for s in score.values:
        if np.isnan(s):
            out.append(0.0); continue
        raw_lv = int(np.searchsorted(C.EXPO_THR, s, side="right"))
        if lv is None:
            lv = raw_lv
        else:
            while lv < 4 and s > C.EXPO_THR[lv] + h:
                lv += 1
            while lv > 0 and s < C.EXPO_THR[lv - 1] - h:
                lv -= 1
        out.append(C.EXPO_LEVELS[lv])
    return pd.Series(out, index=score.index)


def exposure_binary(score: pd.Series, entry=None, exit_=None):
    """二元進出場：分數 >= entry 才進場(1.0)，持有中分數 < exit_ 才出清(0.0)，其餘維持原狀。
    進場與出場門檻不同＝內建遲滯（進 80／出 45）。NaN 一律視為空手。"""
    entry = C.STRAT_ENTRY if entry is None else entry
    exit_ = C.STRAT_EXIT if exit_ is None else exit_
    eps, lv, out = 1e-9, 0.0, []
    for s in score.values:
        if np.isnan(s):
            lv = 0.0
        elif lv == 0.0 and s >= entry - eps:
            lv = 1.0
        elif lv == 1.0 and s < exit_ - eps:
            lv = 0.0
        out.append(lv)
    return pd.Series(out, index=score.index)


LAYER_NAMES = {"A": "價格", "B": "流動性", "C": "景氣", "D": "廣度"}


def lights(raw: pd.DataFrame):
    """各層偏多比例 → G(≥67%) / Y(≥40%) / R / N(無資料)。回傳 (DataFrame 比例, DataFrame 燈號)。"""
    share, light = {}, {}
    for L in "ABCD":
        cols = [k for k in C.CORE if k.startswith(L) and k in raw.columns]
        if not cols:
            continue
        b = (raw[cols] > 0).astype(float).where(raw[cols].notna())
        sh = b.mean(axis=1)
        share[L] = sh
        light[L] = sh.map(lambda x: "N" if pd.isna(x) else "G" if x >= 0.67 else "Y" if x >= 0.40 else "R")
    return pd.DataFrame(share), pd.DataFrame(light)
