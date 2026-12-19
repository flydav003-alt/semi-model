"""Phase 1：資料下載、快取、品質檢查、(測試用)合成資料。"""
from __future__ import annotations
import time
from dataclasses import dataclass, field
from datetime import date
import numpy as np
from pathlib import Path
import pandas as pd
import config as C


@dataclass
class Data:
    daily: pd.DataFrame                      # 對齊到 SOX 交易日曆的日資料
    raw_prices: dict                         # 各標的原始日曆（回測用）
    monthly: dict                            # name -> DataFrame(period, value, release_date, est)
    last_dates: dict = field(default_factory=dict)
    quality: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    sources: dict = field(default_factory=dict)
    synthetic: bool = False
    labels: dict = field(default_factory=dict)   # 月資料序列的顯示名稱（代理來源會註明）


# ---------- 抓取 ----------
def _yahoo_once(tk: str, start: str) -> pd.Series:
    import yfinance as yf
    df = yf.download(tk, start=start, auto_adjust=True, progress=False)
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    s = df["Close"].dropna()
    s.index = pd.to_datetime(s.index).tz_localize(None)
    return s.astype(float)


def _yahoo_recent(tk: str) -> pd.Series:
    """備援：改用 Ticker.history 抓最近 3 個月（download 偶爾漏掉最新一天）。"""
    import yfinance as yf
    df = yf.Ticker(tk).history(period="3mo", auto_adjust=True)
    s = df["Close"].dropna()
    s.index = pd.to_datetime(s.index).tz_localize(None).normalize()
    return s.astype(float)


def _behind(s: pd.Series) -> int:
    import health as HL
    return HL.bdays_behind(s.index[-1], HL.expected_last(pd.Timestamp.today()))


def fetch_yahoo(tk: str, start: str = "1993-01-01", tries: int = 3) -> pd.Series:
    import os
    if os.environ.get("SEMI_NO_RETRY") == "1":      # 離線測試用：不重試、不備援
        return _yahoo_once(tk, start)
    """抓價格；最新一筆若落後預期最新日，重試並改用備援來源補最新幾天，仍落後就照實回傳（由健康度與週檢查標示）。"""
    tol = 2 if tk.endswith((".TW", ".TWO")) or tk == "^TWII" else 1
    best, last_err = None, None
    for i in range(tries):
        try:
            s = _yahoo_once(tk, start)
            if best is None or s.index[-1] > best.index[-1]:
                best = s
            if _behind(best) <= tol:
                break
        except Exception as e:  # noqa
            last_err = e
        if i < tries - 1:
            time.sleep(3 * (i + 1))
    if best is not None and _behind(best) > tol:
        try:
            rec = _yahoo_recent(tk)
            new = rec[rec.index > best.index[-1]]
            if len(new):
                best = pd.concat([best, new]).sort_index()
        except Exception as e:  # noqa
            last_err = last_err or e
    if best is None:
        raise last_err or RuntimeError(f"{tk} 抓取失敗")
    return best


def _fred_key():
    """可選：免費 FRED API key（https://fred.stlouisfed.org/docs/api/api_key.html）。環境變數 FRED_API_KEY 或根目錄 fred_key.txt（一行）。"""
    import os
    k = os.environ.get("FRED_API_KEY", "").strip()
    if not k:
        try:
            k = (Path(__file__).resolve().parent / "fred_key.txt").read_text(encoding="utf-8").strip()
        except Exception:
            k = ""
    return k


def fetch_fred(sid: str) -> pd.Series:
    """V1.22 起：不再用 pandas 直接讀網址（預設 Python-urllib 的 User-Agent 會被 FRED 擋成 403）。
    改用 requests＋瀏覽器 User-Agent，失敗重試 3 次；有 FRED API key 就優先走官方 API（最穩）。"""
    import io, time as _t, requests
    hdr = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
           "Accept": "text/csv,application/json;q=0.9,*/*;q=0.8"}
    key, last = _fred_key(), None
    for attempt in range(3):
        try:
            if key and attempt < 2:          # 有 key：前兩次走官方 API，第三次退回 CSV 網址
                r = requests.get("https://api.stlouisfed.org/fred/series/observations", params=dict(series_id=sid, api_key=key, file_type="json"), headers=hdr, timeout=45)
                r.raise_for_status()
                o = pd.DataFrame(r.json()["observations"])
                s = pd.Series(pd.to_numeric(o["value"], errors="coerce").values, index=pd.to_datetime(o["date"])).dropna()
            else:
                r = requests.get("https://fred.stlouisfed.org/graph/fredgraph.csv", params=dict(id=sid), headers=hdr, timeout=45)
                r.raise_for_status()
                df = pd.read_csv(io.StringIO(r.text), na_values=".", parse_dates=[0])      # pandas 3：用 parse_dates，不要把 datetime 指派回 str 欄位
                s = df.set_index(df.columns[0]).iloc[:, 0].dropna().astype(float)
            s.index = pd.DatetimeIndex(s.index)
            if len(s) == 0:
                raise ValueError("FRED 回傳空資料")
            return s.astype(float)
        except Exception as e:  # noqa
            last = e
            if attempt < 2:
                _t.sleep(2 * (attempt + 1))
    raise last


def _read(p):
    return pd.read_csv(p, index_col=0, parse_dates=True).iloc[:, 0]


def cached(name, fetch, refresh, warns, max_age_h=20):
    C.CACHE.mkdir(parents=True, exist_ok=True)
    p = C.CACHE / f"{name}.csv"
    fresh = p.exists() and (time.time() - p.stat().st_mtime) / 3600 < max_age_h
    if fresh and not refresh:
        return _read(p)
    try:
        s = fetch().dropna()
        if len(s) < 50:
            raise ValueError("資料過短")
        s.to_csv(p)
        return s
    except Exception as e:  # noqa
        if p.exists():
            old = _read(p)
            warns.append(f"{name}: 抓取失敗({type(e).__name__}: {str(e)[:60]})，改用舊快取（最後資料日 {old.index[-1].date()}），資料可能過期")
            return old
        warns.append(f"{name}: 抓取失敗且無快取，已略過")
        return None


# ---------- 手動月資料 ----------
def load_manual(warns):
    out = {}
    for name, fn in C.MANUAL_FILES.items():
        p = C.MANUAL / fn
        if not p.exists():
            continue
        try:
            df = pd.read_csv(p)
            df["period"] = pd.to_datetime(df["period"].astype(str)) + pd.offsets.MonthEnd(0)
            df["value"] = pd.to_numeric(df["value"], errors="coerce")
            rd = pd.to_datetime(df.get("release_date"), errors="coerce") if "release_date" in df else pd.Series(pd.NaT, index=df.index)
            est = rd.isna()
            rd = rd.fillna(df["period"] + pd.Timedelta(days=C.DEFAULT_LAG_DAYS[name]))
            df = pd.DataFrame({"period": df["period"], "value": df["value"], "release_date": rd, "est": est}).dropna(subset=["value"])
            if len(df) < 24:
                warns.append(f"{fn}: 少於 24 筆，已略過")
                continue
            out[name] = df.sort_values("period").reset_index(drop=True)
            if est.any():
                warns.append(f"{fn}: {int(est.sum())} 筆缺 release_date，以預設落差估計")
        except Exception as e:  # noqa
            warns.append(f"{fn}: 讀取失敗 {e}")
    return out



# ---------- 月資料自動抓取 ----------
def fetch_finmind_tsmc() -> pd.DataFrame:
    import os, requests
    prm = {"dataset": "TaiwanStockMonthRevenue", "data_id": "2330", "start_date": "2000-01-01"}
    tok = os.environ.get("FINMIND_TOKEN")
    if tok:
        prm["token"] = tok
    r = requests.get(C.FINMIND_URL, params=prm, timeout=60)
    r.raise_for_status()
    js = r.json()
    rows = js.get("data") or []
    if not rows:
        raise ValueError(f"FinMind 無資料：{js.get('msg')}")
    df = pd.DataFrame(rows)
    if {"revenue_year", "revenue_month"} <= set(df.columns):
        per = pd.to_datetime(df["revenue_year"].astype(int).astype(str) + "-" + df["revenue_month"].astype(int).astype(str) + "-01")
    else:   # 退而求其次：date 為公布月份，營收所屬月份為前一個月
        per = pd.to_datetime(df["date"]) - pd.offsets.MonthBegin(1)
    out = pd.DataFrame({"period": per + pd.offsets.MonthEnd(0), "value": pd.to_numeric(df["revenue"], errors="coerce")})
    return out.dropna().drop_duplicates("period", keep="last").sort_values("period").reset_index(drop=True)


def fetch_fred_first(cands) -> tuple[pd.Series, str]:
    err = []
    for sid in cands:
        try:
            s = fetch_fred(sid)
            if len(s) >= 50:
                return s, sid
            err.append(f"{sid}:過短")
        except Exception as e:  # noqa
            err.append(f"{sid}:{type(e).__name__}")
    raise ValueError("候選代碼皆失敗 " + ",".join(err))


def _monthly_cache(name, fetch, refresh, warns, max_age_h=72):
    """月資料快取（period,value,src）；抓取失敗改用舊快取。"""
    C.CACHE.mkdir(parents=True, exist_ok=True)
    p = C.CACHE / f"m_{name}.csv"
    fresh = p.exists() and (time.time() - p.stat().st_mtime) / 3600 < max_age_h
    if not (fresh and not refresh):
        try:
            df, src = fetch()
            if len(df) < 24:
                raise ValueError("資料過短")
            df = df.copy(); df["src"] = src
            df.to_csv(p, index=False)
            return df
        except Exception as e:  # noqa
            if not p.exists():
                warns.append(f"{name}: 自動抓取失敗({type(e).__name__}: {e})且無快取，該月資料已略過")
                return None
            warns.append(f"{name}: 自動抓取失敗({type(e).__name__})，改用舊快取")
    d = pd.read_csv(p, parse_dates=["period"])
    return d


def load_auto_monthly(refresh, warns):
    """TSMC 月營收(FinMind) + Philly/Empire 新訂單與庫存 + 美國半導體工業生產(FRED)。"""
    out, labels, srcs = {}, {}, {}

    def finish(name, df, lag, est, label):
        d = pd.DataFrame({"period": pd.to_datetime(df["period"]), "value": df["value"].astype(float)}).dropna()
        d["release_date"] = d["period"] + pd.Timedelta(days=lag)
        d["est"] = est
        out[name] = d.sort_values("period").reset_index(drop=True)
        labels[name] = label
        srcs[name] = str(df["src"].iloc[0]) if "src" in df else ""

    df = _monthly_cache("tsmc_revenue", lambda: (fetch_finmind_tsmc(), "FinMind:TaiwanStockMonthRevenue"), refresh, warns)
    if df is not None:
        finish("tsmc_revenue", df, C.TSMC_LAG_DAYS, True, "台積電月營收")
    for name, (label, groups, lag) in C.AUTO_FRED_MONTHLY.items():
        def fetch(groups=groups):
            parts, used = [], []
            for cands in groups:
                try:
                    s, sid = fetch_fred_first(cands)
                except Exception as e:  # noqa
                    warns.append(f"{name}: 部分來源失敗 {e}")
                    continue
                s = s.copy(); s.index = s.index + pd.offsets.MonthEnd(0)
                parts.append(s[~s.index.duplicated(keep="last")]); used.append(sid)
            if not parts:
                raise ValueError("所有 FRED 來源皆失敗")
            m = pd.concat(parts, axis=1).mean(axis=1).dropna()   # 兩個區域調查取平均
            return pd.DataFrame({"period": m.index, "value": m.values}), "FRED:" + "+".join(used)
        df = _monthly_cache(name, fetch, refresh, warns)
        if df is not None:
            finish(name, df, lag, name == "sia_wsts", label)
    return out, labels, srcs


# ---------- 品質檢查 ----------
def quality_check(name, s, kind="price"):
    s = s.dropna()
    d = {"key": name, "n": int(len(s)), "first": str(s.index[0].date()), "last": str(s.index[-1].date()), "flags": []}
    gaps = s.index.to_series().diff().dt.days
    d["max_gap_days"] = int(gaps.max()) if len(gaps) > 1 else 0
    if d["max_gap_days"] > 10 and kind == "price":
        d["flags"].append(f"最大空窗 {d['max_gap_days']} 天")
    if kind == "price":
        r = s.pct_change().abs()
        big = int((r > 0.25).sum())
        d["max_abs_ret"] = float(r.max()) if len(r) else None
        if big:
            d["flags"].append(f"{big} 筆單日變動>25%（疑似拆分/異常，請檢查）")
        if (s <= 0).any():
            d["flags"].append("含非正值")
    return d


# ---------- 主載入 ----------
def load_all(refresh=False, synthetic=False) -> Data:
    if synthetic:
        return make_synthetic()
    warns, frames, last, quality, raw = [], {}, {}, [], {}
    for key, tk in C.YAHOO.items():
        s = cached(f"y_{key}", lambda tk=tk: fetch_yahoo(tk), refresh, warns)
        if s is not None:
            raw[key] = s
            frames[key] = s
            last[key] = s.index[-1]
            quality.append(quality_check(key, s))
    for key, sid in C.FRED.items():
        s = cached(f"f_{key}", lambda sid=sid: fetch_fred(sid), refresh, warns)
        if s is not None:
            last[key] = s.index[-1]
            quality.append(quality_check(key, s, "level"))
            lag = C.FRED_LAG_DAYS.get(key, 0)
            s = s.copy()
            s.index = s.index + pd.Timedelta(days=lag)
            frames[key] = s
    if "SOX" not in frames:
        raise RuntimeError("無法取得 ^SOX 且無快取，無法執行")
    monthly, labels, asrc = load_auto_monthly(refresh, warns)
    manual = load_manual(warns)
    for k, df in manual.items():          # 手動 CSV 優先，覆蓋自動序列
        monthly[k] = df; labels.pop(k, None); asrc[k] = f"手動CSV:{C.MANUAL_FILES[k]}"
    for k, df in monthly.items():
        last[k] = df["release_date"].iloc[-1]
    D = pd.concat(frames, axis=1).sort_index().ffill(limit=7)
    D = D.reindex(raw["SOX"].index)
    src = {k: "Yahoo Finance" for k in C.YAHOO}
    src.update({k: f"FRED:{v}" for k, v in C.FRED.items()})
    src.update(asrc)
    return Data(D, raw, monthly, last, quality, warns, src, False, labels)


# ---------- 合成資料（只用來測試程式流程，數字無任何意義）----------
def make_synthetic(seed=7) -> Data:
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("1994-01-03", pd.Timestamp(date.today()))
    n = len(idx)
    reg = np.zeros(n); s = 1
    for i in range(n):
        if rng.random() < (1 / 380 if s == 1 else 1 / 140):
            s = -s
        reg[i] = s
    ret = rng.normal(np.where(reg > 0, 0.0010, -0.0007), np.where(reg > 0, 0.016, 0.026))
    sox = pd.Series(100 * np.exp(np.cumsum(ret)), idx)
    prices = {"SOX": sox}
    spx_r = 0.35 * ret + rng.normal(0.0003, 0.007, n)
    prices["SPX"] = pd.Series(1000 * np.exp(np.cumsum(spx_r)), idx)

    def mk(beta, idio, start):
        r = beta * ret + rng.normal(0.0002, idio, n)
        p = pd.Series(50 * np.exp(np.cumsum(r)), idx)
        return p[p.index >= start]
    for k, (b, i, st) in {"SMH": (0.95, .006, "2000-06-01"), "SOXX": (0.95, .006, "2001-08-01"), "XSD": (0.85, .009, "2006-02-01"),
                          "NDX": (0.5, .007, "1994-01-03"), "QQQ": (0.5, .007, "1999-03-10"),
                          "NVDA": (1.3, .018, "1999-02-01"), "TSM": (0.9, .012, "1997-10-01"), "AVGO": (1.1, .014, "2009-08-01"),
                          "AMD": (1.2, .02, "1994-01-03"), "MU": (1.1, .018, "1994-01-03"), "ASML": (1.0, .013, "1995-03-01"),
                          "AMAT": (1.0, .012, "1994-01-03"), "LRCX": (1.1, .015, "1994-01-03"), "KLAC": (1.0, .013, "1994-01-03"),
                          "TWII": (0.5, .008, "1994-01-03"), "TSMC_TW": (0.8, .012, "1994-09-05"),
                          "T0050": (0.6, .008, "2003-07-01")}.items():
        prices[k] = mk(b, i, st)
    prices["DXY"] = pd.Series(90 + np.cumsum(rng.normal(0, 0.25, n)).clip(-30, 30) * 0.5, idx)
    prices["VIX"] = pd.Series(14 + 10 * (reg < 0) + np.abs(rng.normal(0, 3, n)), idx)
    prices["USDTWD"] = pd.Series(30 + np.cumsum(rng.normal(0, 0.03, n)) * 0.2, idx)
    lvl = lambda base, sd: pd.Series(base + np.cumsum(rng.normal(0, sd, n)), idx)
    fred = {"DGS10": lvl(4, 0.03).clip(0.5, 9), "DGS2": lvl(3, 0.035).clip(0.1, 9), "T10Y2Y": lvl(0.5, 0.02).clip(-2, 3),
            "DFII10": lvl(1.5, 0.03).clip(-1.5, 4), "DFF": lvl(3, 0.012).clip(0.1, 8), "HY_OAS": lvl(4.5, 0.05).clip(2.5, 12),
            "NFCI": lvl(0, 0.01).clip(-0.8, 1.2)}
    D = pd.concat({**prices, **fred}, axis=1)
    # 月資料：與景氣狀態相關的合成序列
    months = pd.date_range("1994-01-31", pd.Timestamp(date.today()), freq="ME")
    regm = pd.Series(reg, idx).resample("ME").mean().reindex(months).ffill().rolling(6, min_periods=1).mean()
    monthly = {}
    for name, g in {"sia_wsts": 0.006, "tsmc_revenue": 0.009}.items():
        v = 100 * np.exp(np.cumsum(g * regm.values + rng.normal(0.002, 0.02, len(months))))
        rd = months + pd.Timedelta(days=C.DEFAULT_LAG_DAYS[name])
        monthly[name] = pd.DataFrame({"period": months, "value": v, "release_date": rd, "est": False})
    monthly["pmi_new_orders"] = pd.DataFrame({"period": months, "value": 50 + 6 * regm.values + rng.normal(0, 2, len(months)),
                                               "release_date": months + pd.Timedelta(days=3), "est": False})
    monthly["pmi_inventory"] = pd.DataFrame({"period": months, "value": 50 - 2 * regm.values + rng.normal(0, 2, len(months)),
                                             "release_date": months + pd.Timedelta(days=3), "est": False})
    last = {k: v.dropna().index[-1] for k, v in {**prices, **fred}.items()}
    last.update({k: v["release_date"].iloc[-1] for k, v in monthly.items()})
    quality = [quality_check(k, v, "price" if k in prices else "level") for k, v in {**prices, **fred}.items()]
    return Data(D.reindex(sox.index), {k: v for k, v in prices.items()}, monthly, last, quality,
                ["⚠ 合成資料模式：所有數字僅供測試程式流程，沒有任何市場意義"], {k: "合成資料" for k in last}, True)
