"""訊號庫。每個訊號輸出「週頻 margin」：>0 為偏多，<0 為偏空。
週資料點 = 該週最後一個交易日收盤；訊號於該日產生，成交一律 T+1（見 analytics）。"""
from __future__ import annotations
from dataclasses import dataclass, field
import numpy as np
import pandas as pd
import config as C


@dataclass
class SigSet:
    raw: pd.DataFrame
    meta: dict
    extras: dict      # name -> dict(mask, valid, label, layer, src)
    wd: pd.DatetimeIndex
    det: dict = field(default_factory=dict)   # name -> 現值/門檻明細（顯示用，不影響分數）


def week_dates(s: pd.Series) -> pd.DatetimeIndex:
    idx = s.dropna().index
    g = pd.Series(idx, index=idx).groupby(idx.to_period("W-FRI")).last()
    return pd.DatetimeIndex(g.values)


def build_signals(data) -> SigSet:
    D = data.daily
    sox = D["SOX"].dropna()
    wd = week_dates(sox)
    has = lambda *k: all(x in D.columns and D[x].notna().sum() > 300 for x in k)
    wk = lambda col: D[col].reindex(wd)
    mon = lambda s: s.reindex(wd, method="ffill")
    raw, meta = {}, {}
    det = {}

    def dt(name, a, b, kind, afmt, bfmt, alab, blab, rule, low=False, dunit="%", extra=None):
        """記下訊號的『現值 a』與『比較值 b』。a>b 偏多（low=True 則 a<b 偏多）。kind: lvl＝比例差、abs＝絕對差。"""
        if name not in raw:
            return
        det[name] = dict(a=a.reindex(wd), b=(b.reindex(wd) if hasattr(b, "reindex") else pd.Series(float(b), index=wd)),
                         kind=kind, afmt=afmt, bfmt=bfmt, alab=alab, blab=blab, rule=rule, low=low, dunit=dunit, extra=extra or {})

    def add(name, layer, label, ser, src, fmt="pct"):
        raw[name] = ser.reindex(wd)
        meta[name] = dict(layer=layer, label=label, src=src, fmt=fmt)

    def rel(name, fn):
        df = data.monthly.get(name)
        if df is None:
            return None
        ser = df.set_index("period")["value"].sort_index()
        f = fn(ser).dropna()
        if f.empty:
            return None
        rd = df.set_index("period")["release_date"].reindex(f.index)
        out = pd.Series(f.values, index=pd.DatetimeIndex(rd.values)).sort_index()
        out = out[~out.index.duplicated(keep="last")]
        return out.reindex(wd, method="ffill")

    def relp(name):
        """月資料『最新已公布的資料期間』（period）對應到每週，顯示用。"""
        df = data.monthly.get(name)
        if df is None:
            return None
        ps = pd.Series(pd.DatetimeIndex(df["period"].values), index=pd.DatetimeIndex(df["release_date"].values)).sort_index()
        ps = ps[~ps.index.duplicated(keep="last")]
        return ps.reindex(wd, method="ffill")

    c = wk("SOX")
    # ---- A 價格趨勢 ----
    mc = sox.resample("ME").last()
    for n in (10, 20, 40):
        add(f"A1_m{n}", "A", f"月收盤 vs 月MA{n}", mon(mc / mc.rolling(n).mean() - 1), ["SOX"])
        dt(f"A1_m{n}", mon(mc), mon(mc.rolling(n).mean()), "lvl", "n0", "n0", "費半月收盤", f"月MA{n}",
           f"費半「月收盤」高於「月收盤的 {n} 個月平均」＝偏多。月資料：月中沿用上月底的數字，每月只更新一次。",
           extra=dict(asof=mon(pd.Series(mc.index, index=mc.index))))
    m10, m20 = mc.rolling(10).mean(), mc.rolling(20).mean()
    a2 = pd.concat([m10 / m20 - 1, m10 / m10.shift(1) - 1, m20 / m20.shift(1) - 1], axis=1).min(axis=1)
    add("A2_m10_20", "A", "月MA10>MA20 且兩者上升", mon(a2), ["SOX"])
    for n in (20, 30, 40):
        add(f"A3_w{n}", "A", f"週收盤 vs 週MA{n}", c / c.rolling(n).mean() - 1, ["SOX"])
        dt(f"A3_w{n}", c, c.rolling(n).mean(), "lvl", "n0", "n0", "費半週收盤", f"週MA{n}", f"費半週收盤高於 {n} 週均線＝偏多。")
    dd = c / c.rolling(52).max() - 1
    add("A4_dd10", "A", "距52週高點回撤 < 10%", dd + 0.10, ["SOX"])
    if has("SPX"):
        ratio = c / wk("SPX")
        add("A5_rs", "A", "費半/S&P500 相對強弱 vs 26週均線", ratio / ratio.rolling(26).mean() - 1, ["SOX", "SPX"])
        dt("A5_rs", ratio, ratio.rolling(26).mean(), "lvl", "n3", "n3", "費半÷S&P500", "該比值的26週均線",
           "費半相對標普的強弱比值，高於自己的 26 週均線＝半導體相對大盤轉強＝偏多。",
           extra=dict(sox=c, spx=wk("SPX")))
    d = c.diff()
    up, dn = d.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean(), (-d.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean()
    rsi = 100 - 100 / (1 + up / dn)
    add("A6_rsi", "A", "週RSI14 > 50", (rsi - 50) / 50, ["SOX"], "num")
    macd = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
    add("A6_macd", "A", "週MACD 柱狀體 > 0", (macd - macd.ewm(span=9, adjust=False).mean()) / c, ["SOX"])
    if has("VIX"):
        v = wk("VIX")
        add("A7_vix", "A", "VIX 低於其52週中位數", v.rolling(52).median() / v - 1, ["VIX"])
        dt("A7_vix", v, v.rolling(52).median(), "lvl", "n2", "n2", "VIX 週收盤", "VIX 52週中位數",
           "VIX 低於過去 52 週的中位數＝市場不恐慌＝偏多（VIX 要『低於』中位數才算多）。", low=True)
    # ---- B 流動性/總經 ----
    if has("DXY"):
        x = wk("DXY")
        add("B1_dxy", "B", "美元指數 < 20週均線", x.rolling(20).mean() / x - 1, ["DXY"])
        dt("B1_dxy", x, x.rolling(20).mean(), "lvl", "n2", "n2", "美元指數 週收盤", "美元指數 20週均線",
           "美元指數低於 20 週均線＝美元走弱＝資金寬鬆＝偏多（要『低於』均線才算多）。", low=True)
        add("B1_dxy13", "B", "美元指數 13週變動 < 0", -(x / x.shift(13) - 1), ["DXY"])
    if has("DGS10"):
        add("B2_y10", "B", "10年殖利率 13週變動 < 0", -(wk("DGS10") - wk("DGS10").shift(13)), ["DGS10"], "pp")
        dt("B2_y10", wk("DGS10"), wk("DGS10").shift(13), "abs", "n2%", "n2%", "10年殖利率(現在)", "13週前的10年殖利率",
           "10 年殖利率比 13 週前低（利率下行）＝偏多。", low=True, dunit="pp")
    if has("DFII10"):
        add("B3_real", "B", "10年實質利率 13週變動 < 0", -(wk("DFII10") - wk("DFII10").shift(13)), ["DFII10"], "pp")
    if has("DFF"):
        add("B4_ff", "B", "政策利率非升息期(26週變動<0.10)", 0.10 - (wk("DFF") - wk("DFF").shift(26)), ["DFF"], "pp")
        dt("B4_ff", wk("DFF"), wk("DFF").shift(26) + 0.10, "abs", "n2%", "n2%", "聯邦基金利率(現在)", "26週前利率 +0.10",
           "政策利率相比 26 週前上升不到 0.10 個百分點（沒在升息）＝偏多。", low=True, dunit="pp",
           extra=dict(ref=wk("DFF").shift(26)))
    if has("HY_OAS"):
        add("B5_hy", "B", "高收益債利差 13週變動 < 0", -(wk("HY_OAS") - wk("HY_OAS").shift(13)), ["HY_OAS"], "pp")
        dt("B5_hy", wk("HY_OAS"), wk("HY_OAS").shift(13), "abs", "n2%", "n2%", "高收益債利差(現在)", "13週前的利差",
           "高收益債利差比 13 週前縮小＝信用風險下降＝偏多。", low=True, dunit="pp")
    if has("NFCI"):
        add("B5_nfci", "B", "NFCI 13週變動 < 0", -(wk("NFCI") - wk("NFCI").shift(13)), ["NFCI"], "pp")
        dt("B5_nfci", wk("NFCI"), wk("NFCI").shift(13), "abs", "n3", "n3", "NFCI(現在)", "13週前的NFCI",
           "芝加哥金融狀況指數比 13 週前低（金融環境變寬鬆；負值＝比平均寬鬆）＝偏多。", low=True, dunit="idx")
    if has("T10Y2Y"):
        add("B6_curve", "B", "殖利率曲線 10Y-2Y > 0", wk("T10Y2Y"), ["T10Y2Y"], "pp")
    if has("DGS2"):
        add("B8_y2", "B", "2年殖利率 4週變動 < 0（預期差代理）", -(wk("DGS2") - wk("DGS2").shift(4)), ["DGS2"], "pp")
        dt("B8_y2", wk("DGS2"), wk("DGS2").shift(4), "abs", "n2%", "n2%", "2年殖利率(現在)", "4週前的2年殖利率",
           "2 年殖利率比 4 週前低（市場預期降息／少升息）＝偏多。", low=True, dunit="pp")
    # ---- C 景氣循環（月資料，按公布日生效）----
    yoy = lambda s: s / s.shift(12) - 1
    accel = lambda s: yoy(s).rolling(3).mean() - yoy(s).rolling(3).mean().shift(3)
    for nm, tag, lab in [("sia_wsts", "C1", "全球半導體銷售"), ("tsmc_revenue", "C3", "台積電月營收")]:
        lab = data.labels.get(nm, lab)
        a, b = rel(nm, yoy), rel(nm, accel)
        if a is not None:
            add(f"{tag}_yoy", "C", f"{lab} YoY > 0", a, [nm])
            add(f"{tag}_accel", "C", f"{lab} YoY 加速(3m均)", b, [nm])
            pr = relp(nm)
            dt(f"{tag}_yoy", a, 0.0, "abs", "p1", "p1", f"{lab} 最新月 YoY", "0%（持平）",
               "最新公布月份的年增率 > 0（比去年同月多）＝偏多。", dunit="pt", extra=dict(asof=pr))
            dt(f"{tag}_accel", rel(nm, lambda s_: yoy(s_).rolling(3).mean()),
               rel(nm, lambda s_: yoy(s_).rolling(3).mean().shift(3)), "abs", "p1", "p1",
               "近3個月平均 YoY", "3個月前的3個月平均 YoY",
               "年增率的 3 個月平均，比 3 個月前更高（成長在加速）＝偏多。注意：看『加速度』不是看成長多少，YoY 仍高但開始放緩也會判空。",
               dunit="pt", extra=dict(asof=pr, yoy_now=a))
    pn = rel("pmi_new_orders", lambda s: s)
    pi = rel("pmi_inventory", lambda s: s)
    if pn is not None:
        add("C4_no_inv", "C", (data.labels.get("pmi_new_orders", "PMI 新訂單") + (" 減庫存 > 0" if pi is not None else " > 50")),
            ((pn - pi) / 10) if pi is not None else (pn - 50) / 10, ["pmi_new_orders"] + (["pmi_inventory"] if pi is not None else []), "num")
    if has("MU", "SPX"):
        r = wk("MU") / wk("SPX")
        add("C5_mu", "C", "MU/S&P 相對強弱(記憶體代理)", r / r.rolling(26).mean() - 1, ["MU", "SPX"])
        dt("C5_mu", r, r.rolling(26).mean(), "lvl", "n3", "n3", "美光÷S&P500", "該比值的26週均線",
           "美光相對標普的強弱比值高於自己的 26 週均線＝記憶體族群相對轉強＝偏多（記憶體景氣的代理）。")
    eqc = [k for k in C.GROUPS["設備"] if has(k)]
    if eqc and has("SPX"):
        px = pd.DataFrame({k: wk(k) for k in eqc})
        basket = (px / px.apply(lambda s: s.dropna().iloc[0] if s.notna().any() else np.nan)).mean(axis=1)
        r = basket / wk("SPX")
        add("C6_eq", "C", "設備股籃子/S&P 相對強弱(設備訂單代理)", r / r.rolling(26).mean() - 1, eqc + ["SPX"])
        dt("C6_eq", r, r.rolling(26).mean(), "lvl", "n3", "n3", "設備股籃子÷S&P500", "該比值的26週均線",
           "AMAT/LRCX/KLAC/ASML 等權籃子相對標普的強弱，高於 26 週均線＝設備股相對轉強＝偏多（設備訂單的代理）。")
    # ---- D 廣度 ----
    stk = [k for k in C.STOCKS if has(k)]
    if len(stk) >= 4:
        px = pd.DataFrame({k: wk(k) for k in stk})
        ma = px.rolling(40, min_periods=40).mean()
        above = (px > ma).astype(float).where(ma.notna())
        cnt = above.notna().sum(axis=1)
        add("D1_breadth", "D", "成分股站上40週均線比例 > 50%（現有成分股，存活者偏誤）",
            (above.sum(axis=1) / cnt).where(cnt >= 4) - 0.5, stk)
        dt("D1_breadth", (above.sum(axis=1) / cnt).where(cnt >= 4), 0.5, "abs", "p0", "p0", "站上40週均線的比例", "50%（過半）",
           "9 檔權值股（NVDA/TSM/AVGO/AMD/MU/ASML/AMAT/LRCX/KLAC）裡，週收盤站上自己 40 週均線的比例 > 50%＝偏多。",
           dunit="pt100", extra=dict(above=above, px=px, ma=ma, stk=stk))
        ga = pd.DataFrame({g: above[[k for k in cs if k in above]].mean(axis=1) for g, cs in C.GROUPS.items()
                           if any(k in above for k in cs)})
        gu = (ga > 0.5).astype(float).where(ga.notna())
        gc = gu.notna().sum(axis=1)
        add("D3_groups", "D", "次族群(設備/代工/記憶體/設計)過半站上40週線", (gu.sum(axis=1) / gc).where(gc >= 3) - 0.5, stk)
        dt("D3_groups", (gu.sum(axis=1) / gc).where(gc >= 3), 0.5, "abs", "p0", "p0", "過半站上40週線的次族群比例", "50%（過半）",
           "四個次族群（設備、晶圓代工、記憶體、IC設計）裡，有『過半成分股站上 40 週線』的族群占比 > 50%（4 個族群要 ≥3 個）＝偏多。",
           dunit="pt100", extra=dict(ga=ga))
    if has("SOXX", "XSD"):
        r = wk("SOXX") / wk("XSD")
        add("D2_conc", "D", "SOXX/XSD 低於26週均線（集中度下降=擴散）", r.rolling(26).mean() / r - 1, ["SOXX", "XSD"])
        dt("D2_conc", r, r.rolling(26).mean(), "lvl", "n3", "n3", "SOXX÷XSD（市值加權÷等權）", "該比值的26週均線",
           "市值加權的 SOXX 相對等權重的 XSD，低於自己的 26 週均線＝大型股沒有獨強、漲勢往小型股擴散＝偏多（要『低於』均線才算多）。", low=True)

    R = pd.DataFrame(raw, index=wd)
    extras = {}

    def ex(name, label, layer, mask, valid, src):
        extras[name] = dict(mask=mask.reindex(wd).fillna(False).astype(bool), valid=valid.reindex(wd).fillna(False).astype(bool),
                            label=label, layer=layer, src=src)
    # A4 回撤分級
    v = dd.notna()
    ex("A4_dd_lt10", "回撤 < 10%", "A", dd > -0.10, v, ["SOX"])
    ex("A4_dd_10_20", "回撤 10%～20%", "A", (dd <= -0.10) & (dd > -0.20), v, ["SOX"])
    ex("A4_dd_gt20", "回撤 > 20%", "A", dd <= -0.20, v, ["SOX"])
    # B7 四象限
    if has("DFF") and pn is not None:
        hike = (wk("DFF") - wk("DFF").shift(26)) > 0.10
        expn = pn > 50
        ok = wk("DFF").notna() & pn.notna() & wk("DFF").shift(26).notna()
        for nm, lab, m in [("B7_hike_exp", "升息期 × 景氣擴張", hike & expn), ("B7_hike_con", "升息期 × 景氣收縮", hike & ~expn),
                           ("B7_nohike_exp", "非升息期 × 景氣擴張", ~hike & expn), ("B7_nohike_con", "非升息期 × 景氣收縮", ~hike & ~expn)]:
            ex(nm, lab, "B", m, ok, ["DFF", "pmi_new_orders"])
    # C7 營收創高後
    t = rel("tsmc_revenue", lambda s: (s >= s.rolling(12).max()).astype(float).where(s.rolling(12).max().notna()))
    if t is not None:
        ex("C7_rev_high", "台積電最新月營收創12個月新高（檢驗落後性）", "C", t > 0.5, t.notna(), ["tsmc_revenue"])
    # E1
    e1 = [k for k in C.E1_SET if k in R.columns]
    if len(e1) >= 4:
        cnt = (R[e1] > 0).sum(axis=1)
        avail = R[e1].notna().sum(axis=1)
        for N in (2, 3, 4, 5):
            if N <= len(e1):
                ex(f"E1_N{N}", f"E1：{len(e1)} 個獨立訊號中至少 {N} 個偏多", "E", cnt >= N, avail >= 4, e1)
    # E2 提前進場狀態
    need = [k for k in ("A3_w30", "A1_m10", "B1_dxy", "B5_nfci", "D1_breadth") if k in R.columns]
    if len(need) >= 4:
        cond = pd.Series(True, index=wd)
        for k in need:
            cond &= R[k] > 0
        if "D1_breadth" in R:
            cond &= R["D1_breadth"] > R["D1_breadth"].shift(8)
        cyc = [k for k in ("C3_accel", "C1_accel") if k in R.columns]
        if cyc:
            cond &= (R[cyc[0]] <= 0)
        ex("E2_early", "E2：價格先轉強+流動性改善+廣度擴張" + ("+景氣尚未加速" if cyc else "（景氣資料缺，略過該條件）"), "E",
           cond, R[need].notna().all(axis=1), need + cyc)
    # E3 風險狀態
    if "A1_m10" in R and "A5_rs" in R:
        cond = (R["A1_m10"] < 0) & (R["A5_rs"] < 0)
        fs = [k for k in ("C3_yoy", "C1_yoy") if k in R.columns]
        if fs:
            thr = 0.20 if fs[0] == "C3_yoy" else 0.10
            cond &= R[fs[0]] > thr
        ex("E3_risk", "E3：跌破月MA10+相對大盤轉弱" + ("+營收仍強" if fs else "（營收資料缺，略過該條件）"), "E",
           cond, R[["A1_m10", "A5_rs"]].notna().all(axis=1), ["SOX", "SPX"] + fs)
    return SigSet(R, meta, extras, wd, det)
