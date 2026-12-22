"""階段標籤（顯示層，不參與交易）。

把「牛/熊」再細分成 6 個階段，並加上 2 週確認（debounce）與 4 週前/上週/本週的延續性面板。
全部只用「當週已知」資料（擴張分位數、滾動視窗），沒有前視。門檻是一次定下、未做最佳化。
交易規則仍是 model.exposure_binary（進 80／出 45），本模組不影響任何績效數字。
"""
from __future__ import annotations
import numpy as np
import pandas as pd

CONFIRM_WEEKS = 2          # 新階段需連續出現幾週才算「確認」
DD_BEAR = -0.30            # 熊-下跌：距 52 週高點回撤門檻
DD_BASE = -0.20            # 熊-築底：回撤門檻
DD_PULLBACK = -0.10        # 牛-主升 / 回檔分界
SCORE_LOW, SCORE_HIGH, SCORE_BASE_CAP = 45, 80, 65

ORDER = ["牛-主升", "牛-回檔", "過渡", "震盪", "熊-築底", "熊-下跌"]
DESC = {
    "牛-主升": "持有中、距52週高點回撤<10%、週收盤在MA30上",
    "牛-回檔": "持有中，但回撤≥10%或跌破MA30",
    "過渡": "空手、分數45～80且週收盤在MA30上，還沒到進場線",
    "震盪": "其餘：26週區間偏窄，或分數45～80但趨勢不明（這套分數在此沒有邊際）",
    "熊-築底": "空手、回撤>20%、分數<65，且分數較8週前回升或站回MA30",
    "熊-下跌": "空手、回撤>30%、分數<45且8週來沒有回升",
}


def _classify(score, held, dd, w30, tight, dsc):
    out = {}
    for t in score.index:
        s, d = score.get(t), dd.get(t)
        if pd.isna(s) or pd.isna(d):
            continue
        wv = w30.get(t)
        wv = 0.0 if pd.isna(wv) else wv
        tg = bool(tight.get(t)) if pd.notna(tight.get(t)) else False
        ds = dsc.get(t)
        ds = 0.0 if pd.isna(ds) else ds
        if held[t]:
            st = "牛-主升" if (d > DD_PULLBACK and wv > 0) else "牛-回檔"
        elif d < DD_BEAR and s < SCORE_LOW and ds <= 0:
            st = "熊-下跌"
        elif d < DD_BASE and (ds > 0 or wv > 0) and s < SCORE_BASE_CAP:
            st = "熊-築底"
        elif SCORE_LOW <= s < SCORE_HIGH and wv > 0:
            st = "過渡"
        elif tg or SCORE_LOW <= s < SCORE_HIGH:
            st = "震盪"
        else:
            st = "熊-下跌" if (s < SCORE_LOW and d < DD_BEAR) else "震盪"
        out[t] = st
    return pd.Series(out, dtype=object)


def _debounce(st: pd.Series, n: int):
    """回傳 (確認階段序列, 待確認階段序列, 待確認已連續週數序列)。"""
    cur, pend, cnt = None, None, 0
    conf, pnd, pc = [], [], []
    for v in st.values:
        if cur is None:
            cur = v
        elif v != cur:
            if v == pend:
                cnt += 1
            else:
                pend, cnt = v, 1
            if cnt >= n:
                cur, pend, cnt = v, None, 0
        else:
            pend, cnt = None, 0
        conf.append(cur); pnd.append(pend); pc.append(cnt)
    return (pd.Series(conf, index=st.index), pd.Series(pnd, index=st.index, dtype=object),
            pd.Series(pc, index=st.index))


def compute(score, raw, core, sox, wd, e_main, fwd, w30=None, twii=None):
    """回傳可 JSON 化的 dict。score/raw/e_main/fwd 皆以週資料 wd 為索引。"""
    cs = sox.reindex(wd)
    dd = cs / cs.rolling(52, min_periods=26).max() - 1
    rng26 = (cs.rolling(26).max() - cs.rolling(26).min()) / cs.rolling(26).mean()
    tight = rng26 < rng26.expanding(104).quantile(0.25)
    if w30 is None:
        w30 = raw["A3_w30"]
    held = e_main > 0
    dsc = score - score.shift(8)
    raw_st = _classify(score, held, dd, w30, tight, dsc)
    if raw_st.empty:
        return None
    conf, pnd, pc = _debounce(raw_st, CONFIRM_WEEKS)
    t = raw_st.index[-1]

    # 歷史統計（以「確認階段」分組）：12 週前瞻報酬
    r4, r12, r26 = fwd["r4"], fwd["r12"], fwd["r26"]
    from analytics import _indep
    stats = []
    for k in ORDER:
        ix = conf.index[conf == k]
        if not len(ix):
            continue
        a = r12.reindex(ix).dropna()
        m = pd.Series(False, index=fwd.index); m[ix] = True
        h = [r12.reindex(conf.index[conf == k][conf.index[conf == k] < pd.Timestamp("2013-01-01")]).mean(),
             r12.reindex(conf.index[conf == k][conf.index[conf == k] >= pd.Timestamp("2013-01-01")]).mean()]
        stats.append(dict(state=k, desc=DESC[k], weeks=int(len(ix)), indep=int(_indep(np.flatnonzero(m.values), 12)),
                          r4=_f(r4.reindex(ix).mean()), r12=_f(a.mean()), win12=_f((a > 0).mean()) if len(a) else None,
                          p10=_f(a.quantile(.1)) if len(a) else None, r26=_f(r26.reindex(ix).mean()),
                          r12_early=_f(h[0]), r12_late=_f(h[1])))
    # 目前階段已持續幾週
    run = int((conf != conf.shift()).cumsum().iloc[-1])
    weeks_in = int(((conf != conf.shift()).cumsum() == run).sum())

    bulls = (raw[core] > 0).sum(axis=1).where(raw[core].notna().sum(axis=1) > 0)

    def snap(lag):
        i = len(wd) - 1 - lag
        if i < 0:
            return None
        d = wd[i]
        return dict(date=str(d.date()), score=_f(score.get(d)), bulls=(int(bulls.get(d)) if pd.notna(bulls.get(d)) else None),
                    n=int(raw[core].loc[d].notna().sum()), state=conf.get(d), raw_state=raw_st.get(d),
                    dd=_f(dd.get(d)), w30=_f(w30.get(d)))

    hist = [snap(8), snap(4), snap(1), snap(0)]
    ds8 = _f(dsc.iloc[-1])
    trend = "升" if (ds8 or 0) >= 10 else "降" if (ds8 or 0) <= -10 else "平"
    cur_state = conf.iloc[-1]
    s_now, d_now, w_now = float(score.iloc[-1]), float(dd.iloc[-1]), float(w30.iloc[-1])
    hints = {
        "熊-下跌": f"升級到「築底」：分數較8週前回升（目前變動 {ds8:+.0f} 分），或週收盤站回MA30（目前 {w_now*100:+.0f}%），且回撤仍>20%、分數<{SCORE_BASE_CAP}。",
        "熊-築底": f"升級到「過渡」：分數≥{SCORE_LOW}（目前 {s_now:.0f}）且週收盤在MA30上（目前 {w_now*100:+.0f}%）；進場仍需分數≥{SCORE_HIGH}。",
        "過渡": f"進場需分數≥{SCORE_HIGH}（目前 {s_now:.0f}）；若分數掉回<{SCORE_LOW}，則回到熊的階段。",
        "震盪": f"沒有方向：看分數是否站上{SCORE_HIGH}（進場）或跌破{SCORE_LOW}（轉熊）。",
        "牛-主升": f"持有中；分數<{SCORE_LOW}（目前 {s_now:.0f}）才出場；回撤超過10%或跌破MA30會轉為「牛-回檔」。",
        "牛-回檔": f"持有中；分數<{SCORE_LOW}（目前 {s_now:.0f}）才出場；回撤收斂到<10%且在MA30上，回到「牛-主升」。",
    }
    yr = t.year
    yi = [d for d in wd if d.year == yr and d in conf.index]
    ytd = dict(year=yr, dates=[str(d.date()) for d in yi], close=[_f(cs.get(d)) for d in yi],
               score=[_f(score.get(d)) for d in yi], state=[conf.get(d) for d in yi], raw_state=[raw_st.get(d) for d in yi])
    # 完整週資料（前端可切 6M／1Y／2Y／全部）；加權指數對齊同一組週日期，缺的週給 None
    wi = [d for d in wd if d in conf.index]
    tw = None
    if twii is not None and len(twii.dropna()) > 50:
        tw = twii.dropna().reindex(pd.DatetimeIndex(wi), method="ffill")
    wk = dict(dates=[str(d.date()) for d in wi], close=[_f(cs.get(d)) for d in wi],
              score=[_f(score.get(d)) for d in wi], state=[conf.get(d) for d in wi], raw_state=[raw_st.get(d) for d in wi],
              pos=[(int(e_main.get(d) > 0) if pd.notna(e_main.get(d)) else 0) for d in wi],      # 主策略持有（1）／空手（0）：訊號日當週，實際成交為 T+1
              twii=([None if pd.isna(v) else round(float(v), 2) for v in tw.tolist()] if tw is not None else None))
    return dict(
        wk=wk,
        ytd=ytd,
        asof=str(t.date()), confirm_weeks=CONFIRM_WEEKS, state=cur_state, raw_state=raw_st.iloc[-1],
        pending=(pnd.iloc[-1] if pd.notna(pnd.iloc[-1]) else None), pending_weeks=int(pc.iloc[-1]),
        weeks_in=weeks_in, trend=trend, d_score_8w=ds8, hist=hist, hint=hints.get(cur_state, ""),
        stats=stats, desc=DESC, order=ORDER, trans=_trans(conf),
        flips_raw=_flips(raw_st), flips_conf=_flips(conf),
        now=dict(score=s_now, dd=d_now, w30=w_now, range26=_f(rng26.iloc[-1]), tight=bool(tight.iloc[-1]) if pd.notna(tight.iloc[-1]) else None),
        note="階段標籤僅供顯示，不參與進出場；門檻一次定下、未最佳化；統計為看過歷史後的描述，不是樣本外。")


def _f(x):
    return None if x is None or pd.isna(x) else float(x)


def _flips(st):
    yrs = max(len(st) / 52, 1e-9)
    return float(((st != st.shift()).sum() - 1) / yrs)


def _trans(conf):
    """階段轉換機率：(1) 階段結束時，下一個不同階段是哪個；(2) 固定 4/12/26 週後所處階段分布。只用確認階段。"""
    c = conf.dropna()
    run = (c != c.shift()).cumsum()
    st = c.groupby(run).first().tolist()
    wk = c.groupby(run).size().tolist()
    start = [g.index[0] for _, g in c.groupby(run)]
    k = len(ORDER)
    cnt = {a: {b: 0 for b in ORDER} for a in ORDER}
    cnt_e = {a: {b: 0 for b in ORDER} for a in ORDER}
    cnt_l = {a: {b: 0 for b in ORDER} for a in ORDER}
    for i in range(len(st) - 1):
        cnt[st[i]][st[i + 1]] += 1
        (cnt_e if start[i] < pd.Timestamp("2013-01-01") else cnt_l)[st[i]][st[i + 1]] += 1
    dur = {a: [w for s, w in zip(st[:-1], wk[:-1]) if s == a] for a in ORDER}   # 排除尚未結束的最後一段
    nxt = {}
    for a in ORDER:
        n = sum(cnt[a].values())
        nxt[a] = dict(n=n, p={b: (cnt[a][b] / n if n else None) for b in ORDER},
                      n_early=sum(cnt_e[a].values()), n_late=sum(cnt_l[a].values()),
                      p_early={b: (cnt_e[a][b] / sum(cnt_e[a].values()) if sum(cnt_e[a].values()) else None) for b in ORDER},
                      p_late={b: (cnt_l[a][b] / sum(cnt_l[a].values()) if sum(cnt_l[a].values()) else None) for b in ORDER},
                      dur_mean=_f(np.mean(dur[a])) if dur[a] else None, dur_med=_f(np.median(dur[a])) if dur[a] else None)
    ahead = {}
    for h in (4, 12, 26):
        f = c.shift(-h)
        m = pd.crosstab(c, f).reindex(index=ORDER, columns=ORDER).fillna(0)
        ahead[str(h)] = {a: dict(n=int(m.loc[a].sum()), p={b: (float(m.loc[a, b] / m.loc[a].sum()) if m.loc[a].sum() else None) for b in ORDER}) for a in ORDER}
    return dict(next=nxt, ahead=ahead, n_episodes=len(st))
