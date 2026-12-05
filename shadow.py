"""影子策略（只追蹤、不參與實際操作）。

主策略仍是 model.exposure_binary（進 80／出 45，全倉／空手）。這裡把幾個「看起來有改善、但尚未有樣本外證據」的變體並列計算，
每次更新都用同一份資料重算績效與目前曝險；累積真實樣本外紀錄前，不要拿來取代主策略。
"""
from __future__ import annotations
import numpy as np
import pandas as pd
import config as C
import analytics as A
import model as M

MA30 = dict(cut=0.75)   # ① MA30 減倉（S1／S8）：週收盤跌破MA30 → 減 cut（V1.21 起 75%，原 50%）；站回MA30 → 加回全倉
CUT_PCT = f"{MA30['cut']*100:.0f}%"                 # 減掉的比例（文字用）
KEEP_PCT = f"{(1-MA30['cut'])*100:.0f}%"            # 減倉後剩下的比例（文字用）

DEFS = {
    "S1": ("MA30 減倉", f"進出場同主策略(≥80進／<45出)；持有中若週收盤跌破MA30，先減倉{CUT_PCT}（剩{KEEP_PCT}），站回MA30就加回全倉；剩下的{KEEP_PCT}等分數<45才出清。這組規則是看過歷史後挑的（測過近千組變體），僅作樣本外追蹤"),
    "S2": ("橫盤不進場", "出場同主策略(<45)；進場需分數≥80，且26週區間不在歷史最窄25%（非橫盤）"),
    "S4": ("VIX 反向分數", "進出場同主策略(80/45)；但『VIX 低於52週中位數』改成反向（VIX 偏高＝偏多）後重算分數。反向是看到原訊號『弱反向』後才決定的，僅作樣本外追蹤"),
    "S5": ("牛初探單", "進出場同主策略；另外：空手時，若近26週曾自52週高點深跌≥30%、目前仍低於高點≥15%，且成分股站上40週線的比例8週內回升≥0.35，先以50%探單；跌破探單進場價15%停損，主策略進場(分數≥80)後轉全倉。這組參數是看過歷史後挑的（11 次探單），僅作樣本外追蹤"),
    "S7": ("混合探單", "築底探單與牛初探單誰先觸發誰先吃50%，之後另一個探單或主策略(分數≥80)出現就補滿100%；主策略確認後分數<45全數出清（探單階段不套45出場）。築底不設停損、牛初停損15%。參數與規則是看過歷史後挑的，僅供對照"),
    "S8": ("混合探單＋MA30減倉（主要執行）", f"＝混合探單(S7)，主策略確認後再加上MA30減倉：週收盤跌破MA30減{CUT_PCT}（剩{KEEP_PCT}）、站回加回全倉、分數<45全出。2026-12 回測(SOX 1994～，MA30減75%)：年化20.6%、Sharpe 0.86、最大回撤-40.0%（原減50%：20.2%／0.84／-40.0%；主策略15.1%／0.70／-59.2%）；築底探單歷史只有6筆、全在2009年以前，2013年後優勢主要來自牛初探單與MA30的回撤改善，請打折看"),
    "S6": ("築底探單", "進出場同主策略；另外：空手時，若近26週最深跌幅≤-40%、連續4週沒再創26週新低（26週低點發生在4週以前，以週收盤計）、且價格離26週低點不超過15%，先以50%探單；不設停損，探單部位持有到主策略進場(分數≥80)後轉全倉。這組參數是看過歷史後挑的（歷史只有6次探單，全在1996～2009年，2013年後從未觸發；留一熊市檢驗顯示可信的改善約只有表面的一半），僅作樣本外追蹤"),
}

DEFS = {k: DEFS[k] for k in ("S1", "S2", "S4", "S5", "S6", "S7", "S8")}

PROBE = dict(lag=8, thr=0.35, deep=-0.30, dd_min=-0.15, stop=0.15, size=0.5)   # 牛初探單停損 15%（停損掃描：12～15% 最佳）
BOTTOM = dict(deep=-0.40, lowage=4, prem=0.15, stop=None, size=0.5)   # 築底探單（S6）：三個進場條件、不設停損（stop=None），50% 探單，持有到主策略進場轉全倉




def _ma30_trim(score, w30, P=MA30):
    """① MA30 減倉（S1）：空手時分數≥進場線→全倉；持有中分數<出場線→全出；否則全倉遇『週收盤≤MA30』→降為 1-cut，
    降倉後週收盤站上MA30（>0）→加回全倉。進場當週不減倉（同回測 trim_study.py）。回傳曝險序列。"""
    w = w30.fillna(0.0).values; sv = score.values; lv, out = 0.0, []
    for i, sc in enumerate(sv):
        if np.isnan(sc): lv = 0.0
        elif lv == 0.0:
            if sc >= C.STRAT_ENTRY - 1e-9: lv = 1.0
        elif sc < C.STRAT_EXIT - 1e-9: lv = 0.0
        elif lv == 1.0 and w[i] <= 0: lv = 1.0 - P["cut"]
        elif lv < 1.0 and w[i] > 0: lv = 1.0
        out.append(lv)
    return pd.Series(out, index=score.index)


def _cagr(n):
    n = n.dropna()
    return float((1 + n).prod() ** (252 / len(n)) - 1) if len(n) > 250 else None


def _exit_flags(log, last_t):
    """本週（最後一個週五）剛結束的探單：轉主策略＝補到全倉；停損＝出清。供報表提醒用。"""
    le = log[-1] if log else None
    now = bool(le and le["exit"] == str(last_t.date()))
    return dict(converted_now=bool(now and le["why"] == "轉主策略"), stopped_now=bool(now and le["why"] == "停損"), last_exit=le)


def _probe(cs, dd, e_main, breadth, P=PROBE):
    """牛初探單：回傳 (曝險序列, 逐筆紀錄, 目前狀態)。只用當週已知資料；主策略持有時一律 1.0。"""
    mind = dd.rolling(26).min()
    trig = ((breadth - breadth.shift(P["lag"])) >= P["thr"]).fillna(False)
    deep_ok = (mind < P["deep"]).fillna(False)
    dd_ok = (dd < P["dd_min"]).fillna(False)
    out, log, inp, ep, ent = [], [], False, None, None
    for i, t in enumerate(cs.index):
        px = float(cs.iloc[i])
        if e_main.iloc[i] >= 1:
            if inp:
                log.append(dict(entry=str(ent.date()), exit=str(t.date()), entry_px=float(ep), exit_px=px, ret=px / ep - 1, why="轉主策略"))
            inp = False
            out.append(1.0)
            continue
        if inp and P["stop"] is not None and px <= ep * (1 - P["stop"]):
            log.append(dict(entry=str(ent.date()), exit=str(t.date()), entry_px=float(ep), exit_px=px, ret=px / ep - 1, why="停損"))
            inp = False
        if (not inp) and trig.iloc[i] and deep_ok.iloc[i] and dd_ok.iloc[i]:
            inp, ep, ent = True, px, t
        out.append(P["size"] if inp else 0.0)
    state = dict(active=bool(inp), entry_date=str(ent.date()) if inp else None, entry_px=float(ep) if inp else None,
                 new_this_week=bool(inp and ent == cs.index[-1]), trig_now=bool(trig.iloc[-1]),
                 deep_ok=bool(deep_ok.iloc[-1]), dd_ok=bool(dd_ok.iloc[-1]), mind=float(mind.iloc[-1]) if pd.notna(mind.iloc[-1]) else None)
    state.update(_exit_flags(log, cs.index[-1]))
    return pd.Series(out, index=cs.index), log, state


def _bottom(cs, dd, e_main, P=BOTTOM):
    """築底探單（S6）：回傳 (曝險序列, 逐筆紀錄, 目前狀態)。只用當週已知資料；主策略持有時一律 1.0。
    進場＝主策略空手 + 近26週最深跌幅≤deep + 連續lowage週沒再創26週新低 + 價格離26週低點≤prem；停損後當週不再進場。"""
    mind = dd.rolling(26).min()
    lowage = cs.rolling(26).apply(lambda x: int(np.argmin(x[::-1])), raw=True)   # 26週低點在幾週前（0＝本週剛創新低）
    prem = cs / cs.rolling(26).min() - 1
    deep_ok = (mind <= P["deep"]).fillna(False)
    age_ok = (lowage >= P["lowage"]).fillna(False)
    prem_ok = (prem <= P["prem"]).fillna(False)
    trig = (e_main < 1) & deep_ok & age_ok & prem_ok
    out, log, inp, ep, ent, cd = [], [], False, None, None, -1
    for i, t in enumerate(cs.index):
        px = float(cs.iloc[i])
        if e_main.iloc[i] >= 1:
            if inp:
                log.append(dict(entry=str(ent.date()), exit=str(t.date()), entry_px=float(ep), exit_px=px, ret=px / ep - 1, why="轉主策略"))
            inp = False
            out.append(1.0)
            continue
        if inp and P["stop"] is not None and px <= ep * (1 - P["stop"]):
            log.append(dict(entry=str(ent.date()), exit=str(t.date()), entry_px=float(ep), exit_px=px, ret=px / ep - 1, why="停損"))
            inp, cd = False, i
        if (not inp) and trig.iloc[i] and i > cd:
            inp, ep, ent = True, px, t
        out.append(P["size"] if inp else 0.0)
    f = lambda v: float(v) if pd.notna(v) else None
    state = dict(active=bool(inp), entry_date=str(ent.date()) if inp else None, entry_px=float(ep) if inp else None,
                 new_this_week=bool(inp and ent == cs.index[-1]), trig_now=bool(trig.iloc[-1]),
                 deep_ok=bool(deep_ok.iloc[-1]), age_ok=bool(age_ok.iloc[-1]), prem_ok=bool(prem_ok.iloc[-1]),
                 mind=f(mind.iloc[-1]), lowage=(int(lowage.iloc[-1]) if pd.notna(lowage.iloc[-1]) else None), prem=f(prem.iloc[-1]))
    state.update(_exit_flags(log, cs.index[-1]))
    return pd.Series(out, index=cs.index), log, state


EXEC_KEY = "S8"
_ORD = {"築底": 0, "牛初": 1, "主策略": 2}


def _join(L):
    return "＋".join(sorted(L, key=lambda x: _ORD[x]))


def _exec_block(wd, mainv, a_sl, b_sl, s8, cs, dd, why, pr_state, bt_state, db, ma30_w, score_now):
    """主要執行策略（混合探單＋MA30減倉）：逐週事件、目前艙位、本週動作與提醒。只用當週已知資料。"""
    ENT, EXI = C.STRAT_ENTRY, C.STRAT_EXIT
    n = len(wd); ev = []; pe = 0.0; Lp = set(); start = None
    def legs_at(i):
        return {nm for nm, on in (("築底", b_sl[i] > 0), ("牛初", a_sl[i] > 0), ("主策略", bool(mainv[i]))) if on}
    def add(i, kind, src, frm, to):
        T = {"enter50": f"以 50% 探單（{src}）", "enter100": f"全倉進場（{src}）",
             "fill": f"補到 100%：{src}出現，把剩下的 50% 投入", "readd": "把減掉的部位加回全倉（週收盤站回 MA30）",
             "trim": f"減倉到 {KEEP_PCT}（週收盤跌破 MA30）", "stop": "減倉到 50%（牛初探單已停損，保留築底探單 50%）",
             "exit": f"全部出清，回到空手（{src}）",
             "handoff": f"主策略出清（{src}），改由探單部位接手：{frm*100:.0f}% → {to*100:.0f}%"}
        ev.append(dict(date=str(wd[i].date()), kind=kind, src=src, frm=float(frm), to=float(to), text=T[kind]))
    for i in range(n):
        cur = float(s8[i]); L = legs_at(i); mprev = bool(mainv[i - 1]) if i else False
        if pe > 0 and mprev and not mainv[i]:
            if cur > 0: add(i, "handoff", f"分數 <{EXI:.0f}；{_join(L)}探單條件仍成立", pe, cur)
            else: add(i, "exit", f"主策略分數 <{EXI:.0f}", pe, 0.0)
        elif pe == 0 and cur > 0:
            if cur >= 1: add(i, "enter100", f"主策略分數 ≥{ENT:.0f}" if mainv[i] else f"{_join(L)}探單同週觸發", pe, cur)
            else: add(i, "enter50", _join(L) + "探單", pe, cur)
        elif cur > pe + 1e-9:
            if mainv[i] and mprev: add(i, "readd", "站回MA30", pe, cur)
            else: add(i, "fill", (_join(L - Lp) or "主策略") + ("" if "主策略" in (L - Lp) else "探單"), pe, cur)
        elif cur < pe - 1e-9:
            if cur == 0: add(i, "exit", "探單停損，無其他部位", pe, 0.0)
            elif mainv[i] and mprev: add(i, "trim", "跌破MA30", pe, cur)
            else: add(i, "stop", "牛初停損", pe, cur)
        if pe == 0 and cur > 0: start = str(wd[i].date())
        pe, Lp = cur, L
    cur = float(s8[-1]); prev = float(s8[-2]) if n > 1 else 0.0; last = str(wd[-1].date()); L = legs_at(n - 1)
    wk = [e for e in ev if e["date"] == last]
    kinds = {e["kind"] for e in wk}
    if wk:
        e0 = wk[-1]; at = e0["text"]; ak = {"enter50": "enter", "enter100": "enter", "fill": "add", "readd": "add", "trim": "trim", "stop": "trim", "exit": "exit"}.get(e0["kind"]) or ("trim" if e0["to"] < e0["frm"] - 1e-9 else "add" if e0["to"] > e0["frm"] + 1e-9 else "hold")
    elif cur == 0: at, ak = "維持空手，不進場", "flat"
    elif cur >= 1: at, ak = "續抱，不動作", "hold"
    elif mainv[-1]: at, ak = f"維持 {cur*100:.0f}%（MA30 減倉中）", "hold"
    else: at, ak = f"維持探單部位 {cur*100:.0f}%（{_join(L)}探單）", "hold"
    # 持倉標籤與階段
    if cur == 0: label, ph = "空手", "flat"
    elif mainv[-1] and cur >= 1: label, ph = "全倉", "main"
    elif mainv[-1]: label, ph = "MA30 減倉中", "main_trim"
    elif cur >= 1: label, ph = f"{_join(L)}探單雙到齊（主策略尚未確認）", "probe100"
    else: label, ph = f"{_join(L)}探單", "probe"
    # 提醒（HTML；下一個交易日收盤成交）
    fmtq = lambda x: f"{x:,.0f}"
    def detail(nm):
        if nm == "築底":
            return f"近26週最深 {bt_state['mind']*100:.0f}%、止跌 {bt_state['lowage']} 週沒再創26週新低、離26週低點 +{bt_state['prem']*100:.0f}%；<b>不設停損</b>" if bt_state.get("mind") is not None else "築底條件成立；不設停損"
        stop = pr_state.get("entry_px") * (1 - PROBE["stop"]) if pr_state.get("entry_px") else None
        return (f"近26週曾深跌 {pr_state['mind']*100:.0f}%、距52週高點 {dd.iloc[-1]*100:.0f}%" + (f"、成分股站上40週線比例8週回升 {db:+.2f}" if db is not None else "")
                + (f"；停損價 <b>{fmtq(stop)}</b>（-{PROBE['stop']*100:.0f}%）" if stop else "")) if pr_state.get("mind") is not None else "牛初條件成立"
    al = []
    NX = "（下一個交易日收盤成交）"
    for e in wk:
        k, src = e["kind"], e["src"]
        if k == "enter50": al.append(f"<b>探單進場 50%｜{src}</b>本週新觸發：" + "；".join(detail(x) for x in sorted(L - {"主策略"}, key=lambda z: _ORD[z])) + f"。建議先以 <b>50%</b> 進場{NX}，等另一個探單或主策略分數 ≥{ENT:.0f} 再補到 100%。")
        elif k == "enter100": al.append(f"<b>全倉進場</b>：主策略分數 {score_now:.0f} ≥{ENT:.0f}{NX}。" if mainv[-1] else f"<b>全倉進場</b>：{src}（兩個探單同一週觸發，依回測規則直接 100%）{NX}。")
        elif k == "fill": al.append(f"<b>補滿 100%｜{src}</b>：請把剩下的 50% 投入{NX}。" + ("；".join(detail(x) for x in sorted(L - {'主策略'}, key=lambda z: _ORD[z]) if x in src) if "探單" in src else ""))
        elif k == "readd": al.append(f"<b>MA30 站回</b>：週收盤站回MA30（距MA30 {ma30_w*100:+.0f}%），把先前減掉的 {CUT_PCT} <b>加回全倉</b>{NX}。")
        elif k == "trim": al.append(f"<b>MA30 減倉</b>本週新觸發：週收盤跌破MA30（距MA30 {ma30_w*100:+.0f}%）。建議把持股減到 <b>{KEEP_PCT}</b>{NX}；剩下 {KEEP_PCT} 等分數 &lt;{EXI:.0f} 才出清，站回MA30 就加回全倉。")
        elif k == "stop": al.append(f"<b>牛初探單已停損</b>：減到 <b>{cur*100:.0f}%</b>（保留築底探單）{NX}。")
        elif k == "exit":
            al.append(f"<b>全部出清</b>：{src}。回到空手{NX}。")
        elif k == "handoff":
            d_ = e["to"] - e["frm"]
            al.append(f"<b>主策略出清，探單接手</b>：{src}。艙位 {e['frm']*100:.0f}% → <b>{cur*100:.0f}%</b>" + ("（原本就是這個艙位，<b>不需要下單</b>）" if abs(d_) < 1e-9 else f"，{'賣出' if d_ < 0 else '買進'} {abs(d_)*100:.0f}%{NX}") + "。")
    if not wk:
        if cur > 0 and not mainv[-1]:
            parts = []
            for nm, st in (("築底", bt_state), ("牛初", pr_state)):
                if nm in L and st.get("entry_px"): parts.append(f"{nm}：{st['entry_date']} 進場、進場價 {fmtq(st['entry_px'])}、至今 {(float(cs.iloc[-1])/st['entry_px']-1)*100:+.1f}%")
            al.append(f"<b>探單持倉中（{cur*100:.0f}%）</b>：" + "；".join(parts) + f"。等另一個探單或主策略分數 ≥{ENT:.0f} 補到 100%。")
        elif mainv[-1] and cur < 1:
            al.append(f"<b>MA30 減倉中</b>：目前持有 <b>{cur*100:.0f}%</b>，週收盤距MA30 {ma30_w*100:+.0f}%；站回MA30 才加回全倉，分數 &lt;{EXI:.0f} 則全數出清。")
    tbl = [dict(name="築底探單", on=bool("築底" in L), detail=why.get("S6", "")), dict(name="牛初探單", on=bool("牛初" in L), detail=why.get("S5", "")),
           dict(name="主策略(80/45)", on=bool(mainv[-1]), detail=why.get("main", "")), dict(name="MA30 減倉", on=bool(mainv[-1] and cur < 1), detail=why.get("S1", ""))]
    stop_px = pr_state["entry_px"] * (1 - PROBE["stop"]) if ("牛初" in L and pr_state.get("entry_px")) else None
    return dict(name=DEFS[EXEC_KEY][0], exposure=cur, prev=prev, legs=sorted(L, key=lambda x: _ORD[x]), label=label, phase=ph, action=dict(t=at, k=ak),
                changed=bool(wk), alerts=al, events=ev[-14:], n_events=len(ev), all_events=ev, exp_series={str(wd[i].date()): float(s8[i]) for i in range(n)}, since=start if cur > 0 else None, legs_table=tbl,
                stop_px=stop_px, asof=last, week_events=wk)


def _cycles(ev, sox, twii=None):
    """把艙位事件依「完整一輪」（空手 0% → 進場 → 加減倉 → 回到 0%）分組，逐筆算成交價與本輪累計報酬。
    成交價＝訊號週之後的下一個交易日收盤（回測假設）；報酬＝資金報酬（艙位×價格漲跌，現金不計息、不扣成本）。
    費半(SOX)為模型標的；加權指數(TWII)用同一組艙位算，只是對照（非 00631L 實際價）。進行中的一輪用最新收盤估算未實現。"""
    if not ev:
        return []
    last_d = sox.index[-1]
    def pxs(d):
        nxt = sox.index[sox.index > pd.Timestamp(d)]
        fd = nxt[0] if len(nxt) else None
        if fd is None:
            return None, float(sox.iloc[-1]), (float(twii.asof(last_d)) if twii is not None and pd.notna(twii.asof(last_d)) else None), True
        t = float(twii.asof(fd)) if (twii is not None and pd.notna(twii.asof(fd)) and twii.index[0] <= fd) else None
        return fd, float(sox.loc[fd]), t, False
    cyc, cur = [], None
    for e in ev:
        fd, ps, pt, pend = pxs(e["date"])
        if cur is None or (e["frm"] <= 1e-9 and cur["end"] is not None):
            cur = dict(start=e["date"], fill_start=str(fd.date()) if fd is not None else None, end=None, rows=[], eq_s=1.0, eq_t=1.0, e=0.0, ps=None, pt=None, peak=0.0, tw_ok=True)
            cyc.append(cur)
        if cur["e"] > 0 and cur["ps"] is not None:
            cur["eq_s"] *= 1 + cur["e"] * (ps / cur["ps"] - 1)
            if cur["tw_ok"] and pt is not None and cur["pt"] is not None: cur["eq_t"] *= 1 + cur["e"] * (pt / cur["pt"] - 1)
            else: cur["tw_ok"] = False
        if pt is None: cur["tw_ok"] = False
        cur["e"], cur["ps"], cur["pt"] = e["to"], ps, pt
        cur["peak"] = max(cur["peak"], e["to"])
        cur["rows"].append(dict(date=e["date"], fill=str(fd.date()) if fd is not None else None, kind=e["kind"], text=e["text"], frm=e["frm"], to=e["to"],
                                px_s=ps, px_t=pt, cum_s=cur["eq_s"] - 1, cum_t=(cur["eq_t"] - 1) if cur["tw_ok"] else None, pending=pend))
        if e["to"] <= 1e-9:
            cur["end"] = e["date"]
    out = []
    for c in cyc:
        open_ = c["end"] is None
        r_s, r_t = c["eq_s"] - 1, (c["eq_t"] - 1 if c["tw_ok"] else None)
        if open_ and c["e"] > 0:                       # 進行中：用最新收盤估未實現
            ls, lt = float(sox.iloc[-1]), (float(twii.asof(last_d)) if twii is not None and pd.notna(twii.asof(last_d)) else None)
            r_s = c["eq_s"] * (1 + c["e"] * (ls / c["ps"] - 1)) - 1
            r_t = (c["eq_t"] * (1 + c["e"] * (lt / c["pt"] - 1)) - 1) if (c["tw_ok"] and lt is not None and c["pt"] is not None) else None
        f0, f1 = c["rows"][0], c["rows"][-1]
        bh_s = ((f1["px_s"] if not open_ else float(sox.iloc[-1])) / f0["px_s"] - 1) if f0["px_s"] else None
        l_t = (float(twii.asof(last_d)) if twii is not None and pd.notna(twii.asof(last_d)) else None) if open_ else f1["px_t"]
        bh_t = (l_t / f0["px_t"] - 1) if (l_t is not None and f0["px_t"]) else None
        weeks = int(round((pd.Timestamp(f1["date"] if not open_ else str(last_d.date())) - pd.Timestamp(f0["date"])).days / 7))
        out.append(dict(start=c["start"], end=c["end"], open=open_, weeks=weeks, peak=c["peak"], ret_s=float(r_s), ret_t=(float(r_t) if r_t is not None else None),
                        bh_s=(float(bh_s) if bh_s is not None else None), bh_t=(float(bh_t) if bh_t is not None else None), exp_now=float(c["e"]), px_now_s=float(sox.iloc[-1]), rows=c["rows"]))
    return out


def compute(score, raw, sox, wd, e_main, t0, twii=None):
    cs = sox.reindex(wd)
    dd = cs / cs.rolling(52, min_periods=26).max() - 1
    rng26 = (cs.rolling(26).max() - cs.rolling(26).min()) / cs.rolling(26).mean()
    tight = (rng26 < rng26.expanding(104).quantile(0.25)).fillna(False)
    w30 = raw["A3_w30"]
    base = (e_main > 0)
    sv, wv, tv = score.values, w30.values, tight.values

    def run(enter, exit_):
        lv, out = 0.0, []
        for i, s in enumerate(sv):
            if np.isnan(s):
                lv = 0.0
            elif lv == 0.0 and enter(i, s):
                lv = 1.0
            elif lv == 1.0 and exit_(i, s):
                lv = 0.0
            out.append(lv)
        return pd.Series(out, index=score.index)

    w = lambda i: 0.0 if np.isnan(wv[i]) else wv[i]
    exps = {
        "S1": _ma30_trim(score, w30),
        "S2": run(lambda i, s: s >= C.STRAT_ENTRY - 1e-9 and not tv[i], lambda i, s: s < C.STRAT_EXIT - 1e-9),
    }
    core = [k for k in C.CORE if k in raw.columns]
    s4 = None
    if "A7_vix" in raw.columns:
        R4 = raw[core].copy(); R4["A7_vix"] = -R4["A7_vix"]
        s4 = M.score_majority(R4, core)
        v4 = s4.values; lv = 0.0; o4 = []
        for x in v4:
            if np.isnan(x): lv = 0.0
            elif lv == 0.0 and x >= C.STRAT_ENTRY - 1e-9: lv = 1.0
            elif lv == 1.0 and x < C.STRAT_EXIT - 1e-9: lv = 0.0
            o4.append(lv)
        exps["S4"] = pd.Series(o4, index=score.index)
    s5 = pr_log = pr_state = None
    if "D1_breadth" in raw.columns:
        s5, pr_log, pr_state = _probe(cs, dd, e_main, raw["D1_breadth"])
        exps["S5"] = s5
    s6, bt_log, bt_state = _bottom(cs, dd, e_main)
    exps["S6"] = s6
    mainv = (e_main.values >= 1)
    a_sl = np.where(mainv, 0.0, s5.values) if s5 is not None else np.zeros(len(wd))
    b_sl = np.where(mainv, 0.0, s6.values)
    mix = np.minimum(1.0, a_sl + b_sl); e1v = exps["S1"].values
    exps["S7"] = pd.Series(np.where(mainv, 1.0, mix), index=score.index)
    exps["S8"] = pd.Series(np.where(mainv, np.where(e1v > 0, e1v, 1.0), mix), index=score.index)

    # ---- 目前狀態說明（原因）與條件檢查 ----
    sc = float(score.iloc[-1]); ddn = float(dd.iloc[-1]); wn = float(w30.iloc[-1]); tg = bool(tight.iloc[-1])
    ENT, EXI = C.STRAT_ENTRY, C.STRAT_EXIT
    def held_of(k): return bool(exps[k].iloc[-1] > 0) if k in exps else bool(base.iloc[-1])
    why = {}
    why["main"] = (f"持有中，分數 {sc:.0f} ≥{EXI:.0f}，未達出場線" if base.iloc[-1] else f"分數 {sc:.0f} <{ENT:.0f}，未達進場線")
    e1 = exps["S1"]; e1_now = float(e1.iloc[-1]); e1_prev = float(e1.iloc[-2]) if len(e1) > 1 else 0.0
    if e1_now >= 1.0:
        why["S1"] = f"持有中，全倉（週收盤距MA30 {wn*100:+.0f}%）" + ("；本週站回MA30，加回全倉" if 0 < e1_prev < 1 else "")
    elif e1_now > 0:
        why["S1"] = f"持有中，減倉到{e1_now*100:.0f}%（週收盤距MA30 {wn*100:+.0f}%，站回MA30才加回；分數<{EXI:.0f}全出）"
    else:
        why["S1"] = (f"分數 {sc:.0f} <{ENT:.0f}，未達進場線" if sc < ENT else "分數≥80，進場") if not base.iloc[-1] else "已出清"
    if held_of("S2"):
        why["S2"] = f"持有中，分數 {sc:.0f} ≥{EXI:.0f}，未達出場線"
    elif sc >= ENT:
        why["S2"] = "分數≥80，但26週橫盤中，暫不進場" if tg else "分數≥80且非橫盤，可進場"
    else:
        why["S2"] = f"分數 {sc:.0f} <{ENT:.0f}，未達進場線（目前{'橫盤中' if tg else '非橫盤'}）"
    if s4 is not None:
        sc4 = float(s4.iloc[-1]); a7 = float(raw["A7_vix"].iloc[-1])
        if held_of("S4"):
            why["S4"] = f"持有中，反向分數 {sc4:.0f} ≥{EXI:.0f}，未達出場線"
        else:
            why["S4"] = f"反向分數 {sc4:.0f}（主策略 {sc:.0f}；目前 VIX {'高於' if a7 < 0 else '低於'}52週中位數＝{'偏多' if a7 < 0 else '偏空'}），{'未達進場線' if sc4 < ENT else '≥80，可進場'}"
    if s5 is not None:
        b_now = float(raw["D1_breadth"].iloc[-1]); b_old = float(raw["D1_breadth"].shift(PROBE["lag"]).iloc[-1]) if pd.notna(raw["D1_breadth"].shift(PROBE["lag"]).iloc[-1]) else None
        if base.iloc[-1]:
            why["S5"] = "持有中（同主策略，探單只在空手時啟動）"
        elif pr_state["active"]:
            why["S5"] = f"探單中（50%）：{pr_state['entry_date']} 進場、進場價 {pr_state['entry_px']:,.0f}，跌破 {pr_state['entry_px']*(1-PROBE['stop']):,.0f} 停損；主策略分數≥{ENT:.0f} 後轉全倉"
        else:
            miss = []
            if not pr_state["deep_ok"]: miss.append("近26週未曾深跌≥30%")
            if not pr_state["dd_ok"]: miss.append("距52週高點未低於-15%")
            if not pr_state["trig_now"]: miss.append(f"廣度8週升幅 {((b_now-b_old) if b_old is not None else float('nan')):+.2f}（要≥+{PROBE['thr']:.2f}）")
            why["S5"] = "空手，探單未觸發：" + "；".join(miss) if miss else "空手"
    if base.iloc[-1]:
        why["S6"] = "持有中（同主策略，築底探單只在空手時啟動）"
    elif bt_state["active"]:
        why["S6"] = f"探單中（50%）：{bt_state['entry_date']} 進場、進場價 {bt_state['entry_px']:,.0f}（不設停損）；主策略分數≥{ENT:.0f} 後轉全倉"
    else:
        miss = []
        if not bt_state["deep_ok"]: miss.append(f"近26週最深 {bt_state['mind']*100:.0f}%（要 ≤{BOTTOM['deep']*100:.0f}%）" if bt_state["mind"] is not None else "近26週最深跌幅資料不足")
        if not bt_state["age_ok"]: miss.append(f"止跌 {bt_state['lowage']} 週（要連續 ≥{BOTTOM['lowage']} 週沒再創26週新低）" if bt_state["lowage"] is not None else "止跌週數資料不足")
        if not bt_state["prem_ok"]: miss.append(f"離26週低點 +{bt_state['prem']*100:.0f}%（要 ≤+{BOTTOM['prem']*100:.0f}%）" if bt_state["prem"] is not None else "離26週低點資料不足")
        why["S6"] = "空手，築底探單未觸發：" + "；".join(miss) if miss else "空手"
    def run_len(b):
        v = b.values; k = 0
        for x in v[::-1]:
            if x == v[-1]: k += 1
            else: break
        return k
    red_run = 0
    for x in e1.values[::-1]:
        if 0 < x < 1: red_run += 1
        else: break
    red_since = str(e1.index[-red_run].date()) if red_run else None
    checks = dict(
        range=dict(value=float(rng26.iloc[-1]), thr=float(rng26.expanding(104).quantile(0.25).iloc[-1]), tight=tg,
                   weeks=run_len(tight), median=float(rng26.median())),
        ma30=dict(P=MA30, w30=wn, below=bool(wn <= 0), exposure=e1_now, prev=e1_prev, held_main=bool(base.iloc[-1]),
                  new_cut=bool(e1_prev >= 1.0 and 0 < e1_now < 1.0), readd_now=bool(0 < e1_prev < 1 and e1_now >= 1.0),
                  reduced=bool(0 < e1_now < 1.0), weeks=red_run, since=red_since, score=sc),
        held_main=bool(base.iloc[-1]), score=sc)
    if s5 is not None:
        b_old = raw["D1_breadth"].shift(PROBE["lag"]).iloc[-1]
        rets = [x["ret"] for x in pr_log]
        checks["probe"] = dict(P=PROBE, held_main=bool(base.iloc[-1]), dd=ddn, breadth=float(raw["D1_breadth"].iloc[-1]),
                               breadth_old=(float(b_old) if pd.notna(b_old) else None),
                               d_breadth=(float(raw["D1_breadth"].iloc[-1] - b_old) if pd.notna(b_old) else None),
                               stop_px=(pr_state["entry_px"] * (1 - PROBE["stop"]) if pr_state["active"] else None),
                               last_px=float(cs.iloc[-1]), ret_since=(float(cs.iloc[-1] / pr_state["entry_px"] - 1) if pr_state["active"] else None),
                               n_hist=len(rets), win_hist=(float(np.mean([r > 0 for r in rets])) if rets else None),
                               mean_hist=(float(np.mean(rets)) if rets else None), log=pr_log, **pr_state)
    bt_rets = [x["ret"] for x in bt_log]
    checks["bottom"] = dict(P=BOTTOM, held_main=bool(base.iloc[-1]), dd=ddn, last_px=float(cs.iloc[-1]),
                            stop_px=(bt_state["entry_px"] * (1 - BOTTOM["stop"]) if (bt_state["active"] and BOTTOM["stop"] is not None) else None),
                            ret_since=(float(cs.iloc[-1] / bt_state["entry_px"] - 1) if bt_state["active"] else None),
                            n_hist=len(bt_rets), win_hist=(float(np.mean([r > 0 for r in bt_rets])) if bt_rets else None),
                            mean_hist=(float(np.mean(bt_rets)) if bt_rets else None), log=bt_log, **bt_state)
    if s4 is not None:
        a7 = float(raw["A7_vix"].iloc[-1])
        checks["vixrev"] = dict(score_rev=float(s4.iloc[-1]), score=sc, vix_vs_med=(1 / (1 + a7) - 1) if a7 > -0.99 else None, a7=a7,
                                s4_held=held_of("S4"), held_main=bool(base.iloc[-1]), entry=ENT, exit=EXI,
                                weeks=run_len(pd.Series(exps["S4"].values > 0, index=exps["S4"].index) != pd.Series(base.values, index=base.index)))
    db = None
    if s5 is not None:
        bo = raw["D1_breadth"].shift(PROBE["lag"]).iloc[-1]
        db = float(raw["D1_breadth"].iloc[-1] - bo) if pd.notna(bo) else None
    ex = _exec_block(wd, mainv, a_sl, b_sl, exps["S8"].values, cs, dd, why, pr_state or {}, bt_state, db, wn, sc)
    def _hist(px):
        if px is None or len(px.dropna()) < 400: return None
        px = px.dropna(); st = max(exps["S8"].index[0], px.index[0])
        cg = lambda n: float((1 + n).prod() ** (252 / len(n)) - 1)
        md = lambda n: float(((1 + n).cumprod() / (1 + n).cumprod().cummax() - 1).min())
        net, _ = A.backtest(px, A.weekly_to_daily(exps["S8"], px.index), C.MAIN_COST, start=st)
        bh, _ = A.backtest(px, pd.Series(1.0, index=px.index), C.MAIN_COST, start=st)
        return dict(start=str(st.date()), cagr=cg(net), mdd=md(net), bh_cagr=cg(bh), bh_mdd=md(bh))
    ex["hist"] = dict(sox=_hist(sox), tw=_hist(twii))
    ex["cycles"] = _cycles(ex["all_events"], sox, (twii.dropna() if twii is not None else None))
    checks["exec"] = ex
    why["S8"] = f"{ex['label']}｜本週動作：{ex['action']['t']}"
    why["S7"] = f"同主要執行策略但不套MA30減倉（目前曝險 {exps['S7'].iloc[-1]*100:.0f}%）"
    idx = sox.index
    def perf(e):
        net, ex = A.backtest(sox, A.weekly_to_daily(e, idx), C.MAIN_COST, start=t0)
        m = A.metrics(net, ex)
        return dict(cagr=m["cagr"], sharpe=m["sharpe"], mdd=m["mdd"], in_mkt=m["in_mkt"], trades=m["trades"],
                    oos=_cagr(net.loc["2020-01-01":]), since05=_cagr(net.loc["2005-01-01":]))
    rows = [dict(key="main", name="主策略(80/45)", desc="進≥80全倉、持有中<45出清", exposure=float(e_main.iloc[-1]), why=why["main"], **perf(e_main))]
    for k, (nm, ds) in DEFS.items():
        if k not in exps:
            continue
        rows.append(dict(key=k, name=nm, desc=ds, exposure=float(exps[k].iloc[-1]), why=why[k], **perf(exps[k])))
    bh = perf(pd.Series(1.0, index=score.index))
    rows.append(dict(key="bh", name="買進持有", desc="", exposure=1.0, why="", **bh))
    return dict(rows=rows, checks=checks, asof=str(score.index[-1].date()),
                note="影子策略的門檻與減碼比例是看過歷史後挑的（已試驗多組變體），績效偏樂觀；請以之後累積的真實紀錄為準，不要據此取代主策略。")
