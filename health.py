"""資料健康度：每個資料源相對「預期最新日」落後多少，給出 正常／需注意／過期。

為什麼不能只看「距今幾天」：價格資料週末本來就沒有新資料，距今 4 天可能是正常（週一看週五）、
也可能少了一個交易日（週日看週三）。這裡改成：以今天往前推「上一個平日」當預期最新日，
算資料落後幾個平日（交易日的近似；不含各國假日，所以給 1～2 天的容忍值，避免假日誤報）。
月資料／週資料沿用 config.FRESH_LIMIT_DAYS 的「距公布日幾天」規則。
純函式、不連網，可單獨測試：python -c "import health"。
"""
from __future__ import annotations
import numpy as np
import pandas as pd
import config as C

DAILY_TOL = {"default": 1, "tw": 2, "fred": 2}     # 落後「超過」這麼多個平日 → 需注意
TW_KEYS = {"TWII", "TSMC_TW", "T0050"}
STALE_EXTRA = 3                                    # 再多落後這麼多個平日 → 視為過期


def expected_last(today: pd.Timestamp) -> pd.Timestamp:
    """今天往前推的上一個平日（日資料理論上該有的最新一筆）。"""
    d = pd.Timestamp(today).normalize() - pd.Timedelta(days=1)
    while d.weekday() >= 5:
        d -= pd.Timedelta(days=1)
    return d


def bdays_behind(last: pd.Timestamp, exp: pd.Timestamp) -> int:
    last, exp = pd.Timestamp(last).normalize(), pd.Timestamp(exp).normalize()
    if last >= exp:
        return 0
    one = np.timedelta64(1, "D")
    return int(np.busday_count((last.to_datetime64() + one).astype("datetime64[D]"),
                               (exp.to_datetime64() + one).astype("datetime64[D]")))


def _kind(key):
    if key in C.YAHOO:
        return "price"
    if key == "NFCI":
        return "weekly"
    if key in C.FRED:
        return "macro"
    return "monthly"


def assess(inv: list, today: pd.Timestamp) -> list:
    """在每筆 inventory 上補：label、group、health(ok/warn/stale)、behind、expected、lag_text、note。"""
    exp = expected_last(today)
    out = []
    for d in inv:
        d = dict(d)
        k = d["key"]
        kind = _kind(k)
        d["label"] = C.DATA_LABELS.get(k, k)
        d["group"] = {"price": "價格", "macro": "利率與信用", "weekly": "利率與信用", "monthly": "月資料"}[kind]
        lim = C.FRESH_LIMIT_DAYS.get(k, C.DEFAULT_FRESH_DAYS)
        d["limit"] = lim
        sd = d.get("stale_days")
        note = ""
        if kind in ("price", "macro"):
            beh = bdays_behind(pd.Timestamp(d["last"]), exp)
            tol = DAILY_TOL["tw"] if k in TW_KEYS else DAILY_TOL["fred"] if kind == "macro" else DAILY_TOL["default"]
            h = "stale" if (beh > tol + STALE_EXTRA or (sd is not None and sd > lim)) else "warn" if beh > tol else "ok"
            d.update(behind=beh, expected=str(exp.date()))
            d["lag_text"] = "最新" if beh == 0 else f"落後 {beh} 個交易日"
        else:
            h = "stale" if (sd is not None and sd > lim) else "ok"
            d.update(behind=None, expected=None)
            if sd is None:
                d["lag_text"] = "—"
            elif sd < 0:
                d["lag_text"] = f"{-sd} 天後可用"
                note = "最新一期的預估可用日還沒到"
            else:
                d["lag_text"] = f"公布後 {sd} 天"
        if any("估計值" in f for f in d.get("flags", [])):
            note = (note + "；" if note else "") + "公布日含估計值"
        d["health"] = h
        d["stale"] = (h == "stale")
        d["note"] = note
        out.append(d)
    return out


def summary(inv: list, today: pd.Timestamp) -> dict:
    n = lambda s: sum(1 for d in inv if d.get("health") == s)
    return dict(ok=n("ok"), warn=n("warn"), stale=n("stale"), total=len(inv), expected=str(expected_last(today).date()))
