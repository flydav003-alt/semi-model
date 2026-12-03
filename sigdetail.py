"""訊號明細（顯示用，不參與分數、燈號、交易）。

每個核心訊號回答四件事：
  1. 現值是多少、拿來比的門檻是多少、差多少（單位講清楚）
  2. 現在偏多還是偏空、離翻轉還差多少
  3. 最近 N 週這個訊號的數值與狀態（看它是穩定還是一直在翻）
  4. 已經連續幾週同一狀態、最近 26 週翻了幾次

另外輸出「最近 N 週每週的四層燈號與分數」，報告裡摺疊顯示。
這些數字都是用「現在手上的資料」重算每個過去週的值，不是當時存下來的紀錄（那份在 data/track，只從開始追蹤那週起才有）。
"""
from __future__ import annotations
import numpy as np
import pandas as pd
import config as C

N_HIST = 12            # 逐訊號歷史顯示幾週
N_LIGHT = 16           # 燈號歷史顯示幾週

SHORT = {"A1_m10": "月MA10", "A3_w30": "週MA30", "A5_rs": "費半相對強弱", "A7_vix": "VIX",
         "B1_dxy": "美元", "B2_y10": "10Y殖利率", "B4_ff": "政策利率", "B5_hy": "高收益債利差", "B5_nfci": "NFCI",
         "B8_y2": "2Y殖利率", "C1_yoy": "工業生產YoY", "C1_accel": "工業生產加速", "C3_accel": "台積電營收加速",
         "C5_mu": "美光相對強弱", "C6_eq": "設備股相對強弱", "D1_breadth": "站上40週線比例",
         "D2_conc": "集中度(SOXX/XSD)", "D3_groups": "次族群過半"}


def _f(x):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) or pd.isna(x) else float(x)


def _diff(kind, a, b):
    if a is None or b is None:
        return None
    if kind == "lvl":
        return a / b - 1 if b else None
    return a - b


def _flip(kind, a, b):
    """要讓狀態翻轉，現值 a 需要變動多少（相對於今天的 b）。"""
    if a is None or b is None:
        return None
    if kind == "lvl":
        return b / a - 1 if a else None
    return b - a


def _state(raw_k, t):
    v = raw_k.get(t)
    return None if v is None or pd.isna(v) else bool(v > 0)


def _streak(raw_k, t):
    s = (raw_k.loc[:t].dropna() > 0)
    if s.empty:
        return 0
    cur = bool(s.iloc[-1])
    n = 0
    for v in s.values[::-1]:
        if bool(v) != cur:
            break
        n += 1
    return n


def _flips(raw_k, t, weeks=26):
    s = (raw_k.loc[:t].dropna() > 0).astype(int).iloc[-(weeks + 1):]
    return int((s.diff().abs() > 0).sum()) if len(s) > 1 else 0


def _date(x):
    return None if x is None or pd.isna(x) else str(pd.Timestamp(x).date())


def _extra_now(k, d, t, wd):
    """個別訊號的補充資料（只放現在這一週）。"""
    ex, out = d.get("extra") or {}, {}
    if "asof" in ex:
        out["asof"] = _date(ex["asof"].get(t))
    if k == "B4_ff" and "ref" in ex:
        out["ref"] = _f(ex["ref"].get(t))
    if k == "C1_accel" and "yoy_now" in ex:
        out["yoy_now"] = _f(ex["yoy_now"].get(t))
    if k == "A5_rs":
        out["sox"], out["spx"] = _f(ex["sox"].get(t)), _f(ex["spx"].get(t))
    if k == "D1_breadth":
        px, ma = ex["px"].loc[t], ex["ma"].loc[t]
        items = []
        for s in ex["stk"]:
            if pd.notna(px.get(s)) and pd.notna(ma.get(s)) and ma.get(s):
                items.append(dict(sym=s, px=float(px[s]), ma=float(ma[s]), diff=float(px[s] / ma[s] - 1), above=bool(px[s] > ma[s])))
        out["items"] = sorted(items, key=lambda r: -r["diff"])
    if k == "D3_groups":
        ga = ex["ga"].loc[t]
        out["groups"] = [dict(name=g, frac=float(v), above=bool(v > 0.5)) for g, v in ga.items() if pd.notna(v)]
    return out


def build(S, raw: pd.DataFrame, core: list, score: pd.Series, light: pd.DataFrame, share: pd.DataFrame,
          e_main: pd.Series, t_cur, n_hist=N_HIST, n_light=N_LIGHT) -> dict:
    wd = S.wd
    wd = wd[wd <= t_cur]
    weeks = list(wd[-n_hist:])
    sigs, check = [], dict(n=0, bad=0)
    for k in core:
        d = S.det.get(k)
        if d is None:
            continue
        a, b, kind, low = d["a"], d["b"], d["kind"], d["low"]
        hist = []
        for t in weeks:
            av, bv = _f(a.get(t)), _f(b.get(t))
            st = _state(raw[k], t)
            if av is not None and bv is not None and st is not None and av != bv:       # 自我檢查：用 a、b 重判的方向要和模型實際用的 raw 一致
                check["n"] += 1
                if ((av > bv) != low) != st:
                    check["bad"] += 1
            hist.append(dict(date=str(t.date()), a=av, b=bv, diff=_diff(kind, av, bv), state=st))
        av, bv = _f(a.get(t_cur)), _f(b.get(t_cur))
        sigs.append(dict(
            name=k, short=SHORT.get(k, k), layer=k[0], label=S.meta[k]["label"], rule=d["rule"], alab=d["alab"], blab=d["blab"],
            afmt=d["afmt"], bfmt=d["bfmt"], kind=kind, low=low, dunit=d["dunit"],
            now=dict(a=av, b=bv, diff=_diff(kind, av, bv), flip=_flip(kind, av, bv), state=_state(raw[k], t_cur),
                     streak=_streak(raw[k], t_cur), flips26=_flips(raw[k], t_cur), **_extra_now(k, d, t_cur, wd)),
            hist=hist[::-1]))              # 最新在前

    # ---- 每週四層燈號 ----
    lw = list(wd[-n_light:])
    prev_state = {k: (raw[k].loc[:wd[-n_light - 1]].dropna().iloc[-1] > 0 if len(wd) > n_light and raw[k].loc[:wd[-n_light - 1]].notna().any() else None)
                  for k in core}
    lights = []
    for t in lw:
        lay = {}
        for L in light.columns:
            ks = [k for k in core if k[0] == L and k in raw.columns]
            v = raw.loc[t, ks]
            n = int(v.notna().sum())
            lay[L] = dict(light=light[L][t], share=_f(share[L][t]), bulls=int((v > 0).sum()), n=n)
        up, dn = [], []
        for k in core:
            v = raw[k].get(t)
            if v is None or pd.isna(v):
                continue
            st = bool(v > 0)
            if prev_state.get(k) is not None and prev_state[k] != st:
                (up if st else dn).append(SHORT.get(k, k))
            prev_state[k] = st
        sc = _f(score.get(t))
        lights.append(dict(date=str(t.date()), score=sc, bulls=int((raw.loc[t, core] > 0).sum()), n=int(raw.loc[t, core].notna().sum()),
                           grade=(next((nm for lo, nm, _s, _c in C.GRADES if sc is not None and sc >= lo), None)),
                           pattern="".join(lay[L]["light"] for L in lay), layers=lay,
                           held=bool(e_main.get(t, 0) > 0), up=up, down=dn))
    return dict(signals=sigs, lights=lights[::-1], check=check, n_hist=n_hist,
                note="以現有資料重算每個過去週（非當時存檔）；月資料依公布日生效，所以過去週的月資料訊號是『當時已公布』的版本。")
