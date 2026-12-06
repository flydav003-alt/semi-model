"""費城2倍 USD（ProShares Ultra Semiconductors）每日艙位計算。顯示層＋執行建議，不影響主策略、分數與任何績效數字。

策略（回測結論，2026-12）：混合 ＋ 週 MA30 減 75% ＋ 日波動目標 70%
  目標艙位 ＝ 週策略基準艙位（S8：主策略 80/45 ＋ 築底／牛初探單 ＋ 週 MA30 減 75%）× 日波動係數
  日波動係數 ＝ min(1, 70% ÷ (USD 近 20 日報酬標準差 × √252))，向 25% 一級四捨五入（0／25／50／75／100%）
每天收盤後算一次；明日（下一個交易日）收盤依新目標調整（T+1）。基準艙位只在週五收盤後更新；週一到週四沿用上週五的基準。
回測（真實 USD，2007 起，單邊 10bp）：年化 33.1%、最大回撤 −38.7%、Calmar 0.86；長期模擬（SOX 2 倍，1995 起）年化 33.1%、最大回撤 −56.0%。
"""
from __future__ import annotations
import numpy as np
import pandas as pd
import config as C

TV = 0.70            # 日波動目標（年化）
WIN = 20             # 波動視窗（交易日）
STEP = 0.25          # 係數一級
BACKTEST = dict(real=dict(cagr=0.331, mdd=-0.387, calmar=0.86, since="2007"), sim=dict(cagr=0.331, mdd=-0.560, calmar=0.59, since="1995"))
CACHE_NAME = "real_USD.csv"
LOG_NAME = "usd2x_log.csv"
LOG_COLS = ["date", "exec_date", "close", "vol", "scale", "base", "target", "prev_target", "kind"]
COST_BP = 10


def _p(x):
    """百分比文字：整數就不帶小數，12.5% 這種就保留一位。"""
    v = x * 100
    return f"{v:.0f}%" if abs(v - round(v)) < 1e-6 else f"{v:.1f}%"


def _r25(x):
    return float(np.round(x / STEP) * STEP)


def scale_series(close: pd.Series) -> pd.DataFrame:
    """逐日：近 20 日年化波動、原始係數、四捨五入後係數。"""
    r = close.pct_change()
    vol = r.rolling(WIN).std() * np.sqrt(252)
    raw = (TV / vol).clip(upper=1.0)
    sc = (raw / STEP).round() * STEP
    return pd.DataFrame(dict(close=close, ret=r, vol=vol, raw=raw, scale=sc.where(vol.notna())))


def bands():
    """各係數對應的波動區間（係數＝round25(0.7/波動)）。回傳 [(係數, 波動下限, 波動上限)]，波動為年化小數。"""
    out = []
    for s in (1.0, 0.75, 0.5, 0.25, 0.0):
        hi = TV / (s - STEP / 2) if s > STEP / 2 else None      # 波動高於此值就降到下一級
        lo = TV / (s + STEP / 2) if s < 1.0 else 0.0
        out.append(dict(scale=s, vol_lo=lo, vol_hi=hi))
    return out


def _band_of(vol):
    for b in bands():
        if vol >= b["vol_lo"] - 1e-12 and (b["vol_hi"] is None or vol < b["vol_hi"] - 1e-12):
            return b
    return bands()[-1]


def compute(shadow: dict, usd_close: pd.Series, sox_last=None, source: str = "", fetched_ok: bool = True):
    """shadow：SH.compute 的結果；usd_close：USD 日收盤。回傳給報表用的 dict；資料不足回傳 None。"""
    if shadow is None or usd_close is None:
        return None
    ex = (shadow.get("checks") or {}).get("exec")
    if not ex:
        return None
    s = usd_close.dropna()
    if len(s) < WIN + 5:
        return None
    df = scale_series(s)
    wk = pd.Series(ex["exp_series"]); wk.index = pd.to_datetime(wk.index); wk = wk.sort_index()
    base = wk.reindex(s.index, method="ffill").fillna(0.0)          # 每個交易日用「當日以前最近一個週五」的週策略艙位
    df["base"] = base
    df["target"] = (df["base"] * df["scale"]).where(df["scale"].notna())
    d = df.dropna(subset=["scale"]).copy()
    last, prev = d.iloc[-1], (d.iloc[-2] if len(d) > 1 else None)
    asof = d.index[-1]
    nxt = asof + pd.offsets.BDay(1)
    K = (shadow.get("checks") or {})
    m3 = K.get("ma30") or {}
    b0, t_now = float(last["base"]), float(last["target"])
    t_prev = float(prev["target"]) if prev is not None else 0.0
    # 基準艙位說明
    if b0 <= 0:
        why_base = "週策略空手（主策略未進場、也沒有探單）"
    elif ex.get("phase") == "main_trim":
        why_base = f"主策略持有，MA30 減倉中（週收盤距 MA30 {m3.get('w30', 0) * 100:+.0f}%，只留 {_p(b0)}）"
    elif ex.get("phase") == "main":
        why_base = f"主策略持有，全倉（週收盤距 MA30 {m3.get('w30', 0) * 100:+.0f}%）"
    else:
        why_base = f"{ex.get('label', '')}（{_p(b0)}）"
    # 動作
    eps = 1e-9
    if b0 <= 0 and t_prev <= eps:
        kind, text = "flat", "維持空手，不持有 USD"
    elif t_now <= eps and t_prev > eps:
        kind, text = "exit", f"全部出清 USD（{_p(t_prev)} → 0%）"
    elif t_prev <= eps and t_now > eps:
        kind, text = "enter", f"進場：目標 {_p(t_now)}"
    elif t_now > t_prev + eps:
        kind, text = "add", f"加碼：{_p(t_prev)} → {_p(t_now)}（買進 {_p(abs(t_now - t_prev))} 資金）"
    elif t_now < t_prev - eps:
        kind, text = "trim", f"減碼：{_p(t_prev)} → {_p(t_now)}（賣出 {_p(abs(t_now - t_prev))} 資金）"
    else:
        kind, text = "hold", f"維持 {_p(t_now)}，不動作"
    vol = float(last["vol"]); bd = _band_of(vol); bl = bands()
    idx = [b["scale"] for b in bl].index(bd["scale"])
    up = bl[idx - 1] if idx > 0 else None           # 波動再升到哪裡會降一級（更小的係數在 bl 後面）
    nxt_lower = bl[idx + 1] if idx + 1 < len(bl) else None
    rows = []
    for t, r_ in d.tail(12).iloc[::-1].iterrows():
        rows.append(dict(date=str(t.date()), close=float(r_["close"]), ret=float(r_["ret"]) if pd.notna(r_["ret"]) else None, vol=float(r_["vol"]),
                         scale=float(r_["scale"]), base=float(r_["base"]), target=float(r_["target"])))
    stale = (sox_last is not None and asof < pd.Timestamp(sox_last))
    warn = []
    if stale:
        warn.append(f"USD 最新收盤是 {asof.date()}，比費半資料（{pd.Timestamp(sox_last).date()}）舊，今日係數可能還沒更新。")
    if not fetched_ok:
        warn.append("USD 價格這次沒抓到，沿用上次快取；稍後的自動更新會再試，或到 Actions 手動執行一次。")
    return dict(asof=str(asof.date()), exec_date=str(nxt.date()), px=float(last["close"]), ret1d=(float(last["ret"]) if pd.notna(last["ret"]) else None),
                vol=vol, tv=TV, win=WIN, raw_scale=float(last["raw"]), scale=float(last["scale"]), band=dict(scale=bd["scale"], lo=bd["vol_lo"], hi=bd["vol_hi"]),
                up_vol=(bd["vol_hi"] if bd["vol_hi"] else None), down_vol=(bd["vol_lo"] if bd["vol_lo"] > 0 else None),
                base=b0, why_base=why_base, main_held=bool(ex.get("phase") in ("main", "main_trim")), ma30_reduced=bool(ex.get("phase") == "main_trim"),
                ma30_cut=float(C_MA30()), base_label=ex.get("label"), base_asof=ex.get("asof"),
                target=t_now, prev_target=t_prev, kind=kind, action=text, eff=t_now * 2.0, rows=rows, bands=bl, backtest=BACKTEST,
                warn=warn, source=source, n_days=int(len(s)))


def C_MA30():
    import shadow as SH
    return SH.MA30["cut"]


def load_close(synthetic: bool, sox: pd.Series):
    """回傳 (USD 日收盤, 這次是否抓成功, 來源說明)。合成模式用 SOX 推 2 倍，只為了測流程。抓不到網路就用 data/cache/real_USD.csv。"""
    if synthetic:
        r = sox.pct_change().fillna(0.0)
        return (1 + (2 * r).clip(lower=-0.99)).cumprod() * 100, True, "合成資料（僅測流程）"
    from data_layer import fetch_yahoo
    p = C.CACHE / CACHE_NAME
    try:
        s = fetch_yahoo("USD", start="2006-01-01").dropna()
        p.parent.mkdir(parents=True, exist_ok=True)
        s.to_csv(p)
        return s, True, "Yahoo Finance：USD"
    except Exception:
        if p.exists():
            s = pd.read_csv(p, index_col=0, parse_dates=True).iloc[:, 0].dropna()
            return s, False, "上次快取 data/cache/real_USD.csv"
        return None, False, "抓不到 USD 價格"


# ───────────── 樣本外紀錄檔：每次更新把『當天算出的目標艙位』存下來，之後只用這些紀錄算前向績效（不回頭改） ─────────────
def write_log(path, U):
    """upsert 一列（同一資料日只留最新一次）。回傳 True＝有寫入。"""
    import pathlib
    if not U:
        return False
    p = pathlib.Path(path); p.parent.mkdir(parents=True, exist_ok=True)
    row = dict(date=U["asof"], exec_date=U["exec_date"], close=round(U["px"], 4), vol=round(U["vol"], 4), scale=U["scale"], base=U["base"],
               target=U["target"], prev_target=U["prev_target"], kind=U["kind"])
    old = pd.read_csv(p, dtype={"date": str}) if p.exists() else pd.DataFrame(columns=LOG_COLS)
    old = old[old["date"] != row["date"]]
    new = pd.concat([old, pd.DataFrame([row])], ignore_index=True).sort_values("date")
    new[LOG_COLS].to_csv(p, index=False)
    return True


def read_log(path):
    import pathlib
    p = pathlib.Path(path)
    if not p.exists():
        return None
    L = pd.read_csv(p, dtype={"date": str, "exec_date": str})
    if L.empty:
        return None
    L["date"] = pd.to_datetime(L["date"])
    return L.sort_values("date").drop_duplicates("date", keep="last").reset_index(drop=True)


def forward_stats(path, close):
    """只用紀錄檔裡『當時算出的目標艙位』＋之後實際發生的 USD 收盤，算前向（樣本外）績效。
    時序：資料日 t 收盤算出目標 → t 的下一個交易日收盤成交 → 賺的是再下一天的報酬（與回測的 T+1 相同）。
    某天沒跑（紀錄缺口）就沿用最近一筆紀錄的目標，並在 miss 計數；成本用單邊 COST_BP。"""
    L = read_log(path)
    if L is None or close is None:
        return None
    s = close.dropna()
    tgt = L.set_index("date")["target"].astype(float)
    tg = tgt.reindex(s.index, method="ffill")           # 每個交易日『當天以前最近一筆』目標
    pos = tg.shift(2)                                   # 兩個交易日前的決策 → 今天持有
    r = s.pct_change()
    ok = pos.notna() & r.notna()
    first = L["date"].iloc[0]
    ok &= (s.index > first)
    if ok.sum() < 1:
        return dict(n_rows=int(len(L)), n_days=0, first=str(first.date()), last=str(L["date"].iloc[-1].date()), short=True, miss=0)
    pos, r = pos[ok], r[ok]
    net = pos * r - pos.diff().abs().fillna(0.0) * COST_BP / 1e4
    eq, bh = (1 + net).cumprod(), (1 + r).cumprod()
    dd = lambda e: float((e / e.cummax() - 1).min())
    dec_dates = pd.Series(s.index, index=s.index).shift(2)[ok]
    miss = int((~dec_dates.isin(L["date"])).sum())
    n = int(len(net)); y = n / 252
    return dict(n_rows=int(len(L)), n_days=n, first=str(first.date()), start=str(net.index[0].date()), last=str(L["date"].iloc[-1].date()),
                ret=float(eq.iloc[-1] - 1), bh_ret=float(bh.iloc[-1] - 1), mdd=dd(eq), bh_mdd=dd(bh),
                cagr=(float(eq.iloc[-1] ** (1 / y) - 1) if n >= 250 else None), short=bool(n < 60), miss=miss, cost_bp=COST_BP,
                avg_pos=float(pos.mean()),
                recent=[dict(date=str(L["date"].iloc[i].date()), target=float(L["target"].iloc[i]), kind=str(L["kind"].iloc[i]), close=float(L["close"].iloc[i])) for i in range(len(L) - 1, max(-1, len(L) - 11), -1)])
