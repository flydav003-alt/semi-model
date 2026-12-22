"""主程式：python run_all.py [--synthetic] [--refresh]
流程：資料 → 訊號 → 事件研究 → 分數方案比較 → 驗證 → 回測 → 目前狀態 → results.json + index.html"""
from __future__ import annotations
import argparse, json, math, sys, traceback, warnings
from pathlib import Path
warnings.filterwarnings("ignore", message="An input array is constant")
from datetime import datetime, timezone
import numpy as np
import pandas as pd
import config as C
import analytics as A
import model as M
import track as T
import evaluate as EV
import phase as PH
import health as HL
import shadow as SH
import weekcheck as WC
import sigdetail as SD
from data_layer import load_all
from signals import build_signals


clean = A.clean


def stats_block(fwd, mask):
    return {str(h): s for h in C.HORIZONS if (s := A.cond_stats(fwd, mask, h))}


def _cagr(n):
    n = n.dropna()
    return float((1 + n).prod() ** (252 / len(n)) - 1) if len(n) > 250 else None


def _mdd(n):
    n = n.dropna()
    if len(n) < 20:
        return None
    eq = (1 + n).cumprod()
    return float((eq / eq.cummax() - 1).min())


def build_strategy(score, raw, core, sox, e_main, e_lad, t0, t_cur):
    """主策略(二元進出場)：現況、進出場紀錄、230 組網格高原、逐年 walk-forward、分段績效、DSR。"""
    idx = sox.index
    net_of = lambda e: A.backtest(sox, A.weekly_to_daily(e, idx), C.MAIN_COST, start=t0)[0]
    step = C.STRAT_GRID_STEP
    combos = [(en, ex) for en in range(step, 101, step) for ex in range(0, en + 1, step)]
    nets = {c: net_of(M.exposure_binary(score, *c)) for c in combos}
    main_net = net_of(e_main)
    bh_net = net_of(pd.Series(1.0, index=score.index))
    lad_net = net_of(e_lad)
    grid = dict(step=step, ens=sorted({c[0] for c in combos}), exs=sorted({c[1] for c in combos}),
                cagr={f"{en}|{ex}": _cagr(n) for (en, ex), n in nets.items()},
                mdd={f"{en}|{ex}": _mdd(n) for (en, ex), n in nets.items()},
                chosen=[C.STRAT_ENTRY, C.STRAT_EXIT], bh_cagr=_cagr(bh_net), n_combos=len(combos))
    srs = [float(n.mean() / n.std()) for n in nets.values() if n.std() > 0]
    dsr = A.dsr(float(main_net.mean() / main_net.std()), srs, len(main_net), float(main_net.skew()), float(main_net.kurt() + 3))

    # 逐年 walk-forward：每年只用「年初前 26 週」以前的資料，選全期年化最高的 (進,出) 再套用到該年
    picks, parts = {}, []
    for y in range(2005, int(score.index[-1].year) + 1):
        cut = pd.Timestamp(f"{y}-01-01") - pd.Timedelta(weeks=26)
        sc = {c: _cagr(n.loc[:cut]) for c, n in nets.items()}
        sc = {c: v for c, v in sc.items() if v is not None}
        if not sc:
            continue
        best = max(sc, key=sc.get)
        picks[str(y)] = list(best)
        parts.append(nets[best].loc[str(y)])
    wf = None
    if parts:
        w = pd.concat(parts)
        wf = dict(cagr=_cagr(w), mdd=_mdd(w), bh_cagr=_cagr(bh_net.loc[w.index[0]:]), bh_mdd=_mdd(bh_net.loc[w.index[0]:]),
                  fixed_cagr=_cagr(main_net.loc[w.index[0]:]), fixed_mdd=_mdd(main_net.loc[w.index[0]:]), picks=picks, start=str(w.index[0].date()))
    periods = {}
    for k, (a, b) in C.SPLITS.items():
        periods[k] = {nm: dict(cagr=_cagr(n.loc[a:b]), mdd=_mdd(n.loc[a:b])) for nm, n in
                      (("主策略", main_net), ("五級階梯", lad_net), ("買進持有", bh_net))}

    # 進出場紀錄（訊號週 → 下一交易日收盤成交）
    chg = e_main.loc[t0:]
    chg = chg[chg != chg.shift(1).fillna(0.0)]
    trades, open_px = [], None
    for d, v in chg.items():
        nxt = idx[idx > d]
        fill = nxt[0] if len(nxt) else None
        px = float(sox.loc[fill]) if fill is not None else None
        tr = dict(date=str(d.date()), action="進場" if v > 0 else "出場", score=float(score.loc[d]),
                  fill_date=str(fill.date()) if fill is not None else None, fill_px=px, ret=None)
        if v > 0:
            open_px = px
        elif open_px and px:
            tr["ret"] = px / open_px - 1
            open_px = None
        trades.append(tr)
    held = bool(e_main.iloc[-1] > 0)
    n_now = int(raw[core].loc[t_cur].notna().sum())
    bull = int((raw[core].loc[t_cur] > 0).sum())
    need_entry = int(math.ceil(C.STRAT_ENTRY / 100 * n_now - 1e-9))
    exit_max = int(math.ceil(C.STRAT_EXIT / 100 * n_now - 1e-9)) - 1
    open_ret = (float(sox.iloc[-1]) / open_px - 1) if (held and open_px) else None
    rts = [t["ret"] for t in trades if t["ret"] is not None]
    return dict(entry=C.STRAT_ENTRY, exit=C.STRAT_EXIT, held=held, since=trades[-1]["date"] if trades else None,
                n_now=n_now, bull_now=bull, need_entry=need_entry, exit_max=exit_max, open_ret=open_ret,
                n_roundtrips=len(rts), rt_win=(sum(r > 0 for r in rts) / len(rts)) if rts else None,
                rt_mean=(sum(rts) / len(rts)) if rts else None, trades=trades[::-1], grid=grid, wf=wf, periods=periods,
                dsr=dsr, trials=len(combos), lag=C.EXEC_LAG)


def analyze(data, track_dir=None, write_track=False, refresh=False, out_dir=None, usd_log=False):
    # ---- 最新一週是否收完：沒收完（進行中）或資料缺漏，就把最新一週整個拿掉，判讀以「最後一個完整週」為準 ----
    sox_full = data.daily["SOX"].dropna()
    wk_info = dict(WC.last_week_status(sox_full.index[-1]), cutoff_applied=False, partial=None)
    if C.DROP_INCOMPLETE_WEEK and not data.synthetic and not wk_info["complete"]:
        cut, st_ = WC.complete_cutoff(sox_full.index)
        wk_info = dict(st_, cutoff_applied=True)
        wk_info["partial"] = dict(date=str(sox_full.index[-1].date()), close=float(sox_full.iloc[-1]),
                                  ret=float(sox_full.iloc[-1] / sox_full.loc[:cut].iloc[-1] - 1), base_date=str(cut.date()))
        data.daily = data.daily.loc[:cut]
        data.raw_prices = {k: v.loc[:cut] for k, v in data.raw_prices.items()}
        data.warnings.append("最新一週未納入判讀：" + wk_info["reason"] + f"；以 {cut.date()} 收盤的完整週為準")
    wk_info["price_last_real"] = str(sox_full.index[-1].date())
    D = data.daily
    sox = D["SOX"].dropna()
    S = build_signals(data)
    raw, wd = S.raw, S.wd
    fwd = A.forward_table(sox, wd, C.HORIZONS)
    rng = np.random.default_rng(C.SEED)
    today = pd.Timestamp.today().normalize()

    def asof_of(src):
        ds = [data.last_dates[k] for k in src if k in data.last_dates]
        return min(ds) if ds else None

    # ---------- Phase 2：單一訊號事件研究 ----------
    rows = []

    def study(name, mask, valid, label, layer, kind, src, fmt="pct"):
        v = valid.fillna(False).astype(bool)
        if v.sum() < 150:
            return
        res = A.event_study(fwd[v], mask[v], rng)
        if res is None:
            return
        a = asof_of(src)
        last_m = bool(mask.iloc[-1]) if valid.iloc[-1] else None
        res.update(name=name, label=label, layer=layer, kind=kind, src=src, fmt=fmt,
                   state=last_m, asof=str(a.date()) if a is not None else None,
                   stale_days=int((today - a).days) if a is not None else None)
        rows.append(res)

    for name in raw.columns:
        m = S.meta[name]
        study(name, raw[name] > 0, raw[name].notna(), m["label"], m["layer"], "signal", m["src"], m["fmt"])
        rows[-1]["value"] = raw[name].dropna().iloc[-1] if raw[name].notna().any() else None
    for name, e in S.extras.items():
        study(name, e["mask"], e["valid"], e["label"], e["layer"], "state", e["src"])

    # ---------- 參數高原 ----------
    mc = sox.resample("ME").last()
    c = sox.reindex(wd)
    grid = {"monthly": {"ns": [5, 6, 8, 10, 12, 15, 20, 30, 40], "cells": []},
            "weekly": {"ns": [10, 15, 20, 26, 30, 40, 52], "cells": []}}
    for kind, f in (("monthly", lambda n: (mc / mc.rolling(n).mean() - 1).reindex(wd, method="ffill")),
                    ("weekly", lambda n: c / c.rolling(n).mean() - 1)):
        for n in grid[kind]["ns"]:
            x = f(n)
            v = x.notna()
            cell = {"n": n}
            for h in (12, 26):
                s = A.cond_stats(fwd[v], (x > 0)[v], h)
                cell[f"ex{h}"] = s["excess"] if s else None
                cell[f"win{h}"] = s["win"] if s else None
            grid[kind]["cells"].append(cell)
        ex = [c_["ex12"] for c_ in grid[kind]["cells"]]
        for i, c_ in enumerate(grid[kind]["cells"]):
            nb = [ex[j] for j in (i - 1, i, i + 1) if 0 <= j < len(ex) and ex[j] is not None]
            c_["plateau"] = bool(len(nb) >= 2 and all(v > 0 for v in nb))
    grid_cells = sum(len(g["cells"]) for g in grid.values())

    # ---------- Phase 3：分數方案 ----------
    core = [k for k in C.CORE if k in raw.columns]
    fitted, wlog = M.score_fitted(raw, core, fwd["r12"])
    schemes = {"ai": ("其他AI權重", M.score_ai(raw)), "z_equal": ("等權重 z-score", M.score_zeq(raw, core)),
               "majority": ("多數決(偏多訊號比例)", M.score_majority(raw, core)), "fitted": ("Walk-forward 擬合權重", fitted)}
    n_trials = len(rows) + grid_cells + len(schemes) + 4
    for r_ in rows:
        A.verdict(r_, n_trials)

    daily_idx = sox.index
    def ic_of(score, a=None, b=None):
        x = pd.concat([score, fwd["r12"]], axis=1).dropna()
        if a:
            x = x.loc[a:b]
        return float(x.iloc[:, 0].corr(x.iloc[:, 1], method="spearman")) if len(x) > 30 else None

    sch_out, srs = {}, {}
    for key, (lab, sc) in schemes.items():
        if sc.notna().sum() < 200:
            continue
        g = M.grade_series(sc)
        calib = []
        for lo, nm, stars, col in C.GRADES[::-1]:
            s = A.cond_stats(fwd, (g == nm), 12)
            calib.append(dict(grade=nm, n=s["n"] if s else 0, indep=s["indep"] if s else 0,
                              mean12=s["mean"] if s else None, win12=s["win"] if s else None))
        means = [x["mean12"] for x in calib if x["mean12"] is not None and x["n"] >= 20]
        mono = bool(len(means) >= 3 and all(b >= a for a, b in zip(means, means[1:])))
        e_w = M.exposure_from_score(sc)
        t0 = sc.first_valid_index()
        net, e = A.backtest(sox, A.weekly_to_daily(e_w, daily_idx), C.MAIN_COST, start=t0)
        met = A.metrics(net, e)
        srs[key] = (net, e)
        sch_out[key] = dict(label=lab, ic={"ALL": ic_of(sc), **{k: ic_of(sc, a, b) for k, (a, b) in C.SPLITS.items()}},
                            calib=calib, monotonic=mono, perf=met, start=str(t0.date()))
    # 選用規則（事先固定）：預設 z_equal；僅當驗證期 IC 領先預設 > margin 才改用
    best = C.DEFAULT_SCHEME if C.DEFAULT_SCHEME in sch_out else next(iter(sch_out))
    dv = sch_out[best]["ic"]["VAL"] or -9
    for k, v in sch_out.items():
        if v["ic"]["VAL"] is not None and v["ic"]["VAL"] > dv + C.SCHEME_SWITCH_MARGIN:
            best, dv = k, v["ic"]["VAL"]
    score = schemes[best][1]

    # E1 策略（試驗數與 DSR 用）
    e1_sr = {}
    for N in (2, 3, 4, 5):
        k = f"E1_N{N}"
        if k in S.extras:
            ex_d = A.weekly_to_daily(S.extras[k]["mask"].astype(float), daily_idx)
            net, e = A.backtest(sox, ex_d, C.MAIN_COST, start=S.extras[k]["valid"].idxmax())
            if net.std() > 0:
                e1_sr[k] = (net.mean() / net.std(), net)
    trial_srs = [x[0].mean() / x[0].std() for x in srs.values() if x[0].std() > 0] + [v[0] for v in e1_sr.values()]
    for key, (net, e) in srs.items():
        sch_out[key]["dsr"] = A.dsr(net.mean() / net.std(), trial_srs, len(net), float(net.skew()), float(net.kurt() + 3))

    # ---------- 目前狀態 ----------
    share, light = M.lights(raw)
    t_cur = score.dropna().index[-1]
    g_cur = M.grade_of(score[t_cur])
    pat = light.apply(lambda r: "".join(r.values), axis=1)
    grades = M.grade_series(score)
    cur = dict(date=str(t_cur.date()), score=float(score[t_cur]), grade=g_cur, scheme=best, scheme_label=schemes[best][0],
               lights={L: dict(name=M.LAYER_NAMES[L], light=light[L][t_cur], share=share[L][t_cur] if pd.notna(share[L][t_cur]) else None,
                               n=int(sum(1 for k in C.CORE if k.startswith(L) and k in raw.columns and pd.notna(raw[k][t_cur]))))
                       for L in light.columns},
               pattern=pat[t_cur], week_lag_days=int((today - t_cur).days))
    cur["stats_grade"] = stats_block(fwd, grades == g_cur["label"])
    cur["stats_pattern"] = stats_block(fwd, pat == pat[t_cur])
    cur["exposure"] = float(M.exposure_binary(score).iloc[-1])          # 主策略：0=空手 1=持有
    cur["exposure_ladder"] = float(M.exposure_from_score(score).iloc[-1])   # 舊五級階梯（對照）
    cur["flags"] = {k: bool(S.extras[k]["mask"].iloc[-1]) for k in ("E2_early", "E3_risk") if k in S.extras}
    cur["core"] = core                      # 進入燈號/分數的核心訊號（報告右側四層說明用）
    cur["core_info"] = {k: dict(label=S.meta[k]["label"], layer=S.meta[k]["layer"],
                                state=(bool(raw[k][t_cur] > 0) if pd.notna(raw[k][t_cur]) else None)) for k in core}
    try:                                   # 訊號明細＋逐週燈號歷史（顯示層，失敗不影響主流程）
        cur["sigdet"] = SD.build(S, raw, core, score, light, share, M.exposure_binary(score), t_cur)
    except Exception as e:  # noqa
        cur["sigdet"] = None
        data.warnings.append(f"訊號明細計算失敗：{type(e).__name__}: {e}")
    cur["cred"] = T.credibility(cur)         # 可信度標籤（依獨立事件數）
    # dd52：以「最近 365 個日曆天」的收盤最高點計算（不依賴交易日數；與 A4 週資料的 52 週定義一致），並附高點日期/價位
    win = sox[sox.index > sox.index[-1] - pd.Timedelta(days=365)]
    cur["dd52"] = float(sox.iloc[-1] / win.max() - 1)
    cur["dd52_high"] = float(win.max()); cur["dd52_high_date"] = str(win.idxmax().date())
    cur["dd52_last"] = float(sox.iloc[-1]); cur["dd52_last_date"] = str(sox.index[-1].date())

    # ---------- Phase 4/5：回測、基準、槓桿（真 T+1 成交）----------
    MAIN, LAD = "主策略", "五級階梯"
    e_lad = M.exposure_from_score(score)         # 舊主策略，改列對照
    e_main = M.exposure_binary(score)            # 主策略：進>=STRAT_ENTRY、出<STRAT_EXIT
    t0 = score.first_valid_index()
    bt, curves = {}, {}
    targets = {"SOX": data.raw_prices.get("SOX"), "SMH": data.raw_prices.get("SMH"),
               "2330.TW": data.raw_prices.get("TSMC_TW")}
    for tn, px in targets.items():
        if px is None or len(px.dropna()) < 400:
            continue
        px = px.dropna()
        st_ = max(t0, px.index[0])
        ma_m = (raw["A1_m10"] > 0).astype(float)
        strat = {MAIN: A.weekly_to_daily(e_main, px.index), LAD: A.weekly_to_daily(e_lad, px.index),
                 "買進持有": pd.Series(1.0, index=px.index),
                 "月MA10趨勢": A.weekly_to_daily(ma_m, px.index), "200日均線": (px > px.rolling(200).mean()).astype(float)}
        bt[tn] = {}
        for cb in C.COST_BPS:
            bt[tn][str(cb)] = {}
            for sn, ex_ in strat.items():
                net, e = A.backtest(px, ex_, cb, start=st_)
                bt[tn][str(cb)][sn] = A.metrics(net, e)
                if tn == "SOX" and cb == C.MAIN_COST:
                    curves[sn] = (net, e)
    # 槓桿（模擬 2 倍 SOX，扣費用）
    lev = {}
    st_ = t0
    variants = {"2倍 買進持有": pd.Series(1.0, index=daily_idx),
                "2倍 + 主策略": A.weekly_to_daily(e_main, daily_idx),
                "2倍 + 五級階梯": A.weekly_to_daily(e_lad, daily_idx)}
    for nm, ex_ in variants.items():
        net, e = A.backtest(sox, ex_, C.MAIN_COST, lev=2.0, fee=C.LEV_FEE, start=st_)
        lev[nm] = A.metrics(net, e)
    net, e = A.backtest(sox, A.weekly_to_daily(e_main, daily_idx), C.MAIN_COST, start=st_)
    lev["1倍 + 主策略(對照)"] = A.metrics(net, e)
    strategy = build_strategy(score, raw, core, sox, e_main, e_lad, t0, t_cur)
    try:                                   # 階段標籤（顯示層，失敗不影響主流程）
        phase = PH.compute(score, raw, core, sox, wd, e_main, fwd, twii=data.raw_prices.get("TWII"))
    except Exception as e:  # noqa
        phase = None
        data.warnings.append(f"階段標籤計算失敗：{type(e).__name__}: {e}")
    try:                                   # 影子策略（只追蹤，不影響主策略）
        shadow = SH.compute(score, raw, sox, wd, e_main, t0, twii=data.raw_prices.get("TWII"))
        cur["shadow"] = {r_["key"]: r_["exposure"] for r_ in shadow["rows"] if r_["key"] in ("main", "S1", "S2", "S4", "S5", "S6", "S7", "S8")}
        _x = shadow["checks"]["exec"]
        cur["exec"] = dict(exposure=_x["exposure"], label=_x["label"], action=_x["action"]["t"], kind=_x["action"]["k"], legs=_x["legs"])
        if phase and phase.get("wk"):            # 階段圖改畫「主要執行策略」：每週艙位＋事件（探單／補滿／MA30 減倉／出清）
            _byd = {}
            for _e in _x["all_events"]:
                _byd.setdefault(_e["date"], []).append(dict(k=_e["kind"], s=_e["src"], f=_e["frm"], t=_e["to"]))
            _ds = phase["wk"]["dates"]
            phase["wk"]["exec"] = [_x["exp_series"].get(d_) for d_ in _ds]
            phase["wk"]["xev"] = [_byd.get(d_) for d_ in _ds]
    except Exception as e:  # noqa
        shadow = None
        data.warnings.append(f"影子策略計算失敗：{type(e).__name__}: {e}")
    usd2x = None
    try:                                   # 費城2倍 USD 每日艙位（顯示層，失敗不影響主流程）
        import usd2x as UX
        _uc, _ok, _src = UX.load_close(bool(data.synthetic), sox)
        usd2x = UX.compute(shadow, _uc, sox.index[-1], _src, _ok)
        if usd2x is None:
            data.warnings.append("USD 每日艙位沒有算出來（缺 USD 價格或影子策略）")
        else:                              # 樣本外紀錄檔：--usd-log 才寫入（GitHub 週任務與日任務都帶）；有檔就讀來顯示前向績效。合成資料絕不寫入
            _lp = Path(track_dir) / UX.LOG_NAME
            if usd_log and not data.synthetic and _ok:
                UX.write_log(_lp, usd2x)
            elif usd_log and not _ok:
                data.warnings.append("USD 價格這次沒抓到，樣本外紀錄檔沒有新增（避免記到舊資料）。")
            usd2x["fwd"] = UX.forward_stats(_lp, _uc) if not data.synthetic else None
            usd2x["log_on"] = bool(usd_log and not data.synthetic and _ok)
    except Exception as e:  # noqa
        data.warnings.append(f"USD 每日艙位計算失敗：{type(e).__name__}: {e}")
    # 主要執行策略資金曲線（與其他曲線相同成本與 T+1）
    if shadow and (shadow.get("checks") or {}).get("exec"):
        _es = pd.Series(shadow["checks"]["exec"]["exp_series"])
        _es.index = pd.to_datetime(_es.index)
        curves["執行策略"] = A.backtest(sox, A.weekly_to_daily(_es.sort_index(), sox.index), C.MAIN_COST, start=t0)
    # 台股正2 00685L 最新價（只給報告的股數換算用，不參與任何訊號）；2026-07-07 做過 1 拆 24，只抓分割後
    tw2 = None
    if not data.synthetic:
        try:
            from data_layer import fetch_yahoo
            _p = fetch_yahoo("00685L.TW", start="2026-07-07").dropna()
            tw2 = {"px": round(float(_p.iloc[-1]), 2), "date": str(_p.index[-1].date())}
        except Exception as e:  # noqa
            print("00685L 價格抓取失敗（報告改成手動輸入）:", type(e).__name__)

    # 曲線（週取樣）
    cd = {"dates": [str(d.date()) for d in wd[wd >= curves[MAIN][0].index[0]]], "eq": {}, "dd": {}}
    for sn, (net, e) in curves.items():
        eq = (1 + net).cumprod()
        cd["eq"][sn] = eq.reindex(wd[wd >= net.index[0]], method="ffill").round(4).tolist()
        cd["dd"][sn] = (eq / eq.cummax() - 1).reindex(wd[wd >= net.index[0]], method="ffill").round(4).tolist()
    # 指數實際點位（SOX、加權指數），與資金曲線同一組週日期；該指數尚無資料的週給 None（進出場圖右軸用）
    cd["idx"] = {}
    for nm_, key_ in (("費半 SOX", "SOX"), ("加權指數", "TWII")):
        px_ = data.raw_prices.get(key_)
        if px_ is None or len(px_.dropna()) < 50:
            continue
        px_ = px_.dropna()
        sr_ = px_.reindex(pd.DatetimeIndex([pd.Timestamp(d) for d in cd["dates"]]), method="ffill")
        cd["idx"][nm_] = [None if pd.isna(v) else round(float(v), 2) for v in sr_.tolist()]

    # ---------- 事件檢驗 ----------
    evs = []
    sbh = curves["買進持有"][0]; sst = curves[MAIN][0]
    for nm, a, b in C.EVENTS:
        x = sox.loc[a:b]
        if len(x) < 20:
            continue
        sc = score.loc[a:b].dropna()
        evs.append(dict(name=nm, start=a, end=b, sox_ret=float(x.iloc[-1] / x.iloc[0] - 1),
                        sox_mdd=float((x / x.cummax() - 1).min()),
                        score_start=float(sc.iloc[0]) if len(sc) else None, score_min=float(sc.min()) if len(sc) else None,
                        score_end=float(sc.iloc[-1]) if len(sc) else None,
                        strat_ret=float((1 + sst.loc[a:b]).prod() - 1) if len(sst.loc[a:b]) else None,
                        bh_ret=float((1 + sbh.loc[a:b]).prod() - 1) if len(sbh.loc[a:b]) else None))

    # ---------- 輸出 ----------
    sig_rows = [{k: v for k, v in r_.items()} for r_ in rows]
    inv = []
    q = {d["key"]: d for d in data.quality}
    for k, d in q.items():
        a = data.last_dates.get(k)
        d = dict(d, source=data.sources.get(k, ""), stale_days=int((today - a).days) if a is not None else None)
        inv.append(d)
    for k, df in data.monthly.items():
        inv.append(dict(key=k, source=data.sources.get(k, ""), n=int(len(df)), first=str(df.period.iloc[0].date()),
                        last=str(df.period.iloc[-1].date()), flags=(["release_date 含估計值"] if df.est.any() else []),
                        stale_days=int((today - df.release_date.iloc[-1]).days)))
    missing = [k for k in ("sia_wsts", "tsmc_revenue", "pmi_new_orders") if k not in data.monthly]
    warnings = list(data.warnings)
    if missing:
        warnings.append("月資料自動抓取失敗或缺少：" + "、".join(missing) + "（對應的景氣層訊號缺席；價格/流動性/廣度層不受影響）")
    warnings.append("庫存天數、稼動率、CapEx、DRAM/NAND 合約價無免費歷史序列：不入回測（僅供現況人工參考）")
    inv = HL.assess(inv, today)                       # 補 label/group/health/behind/expected/lag_text
    fresh_items = [dict(key=d_["key"], label=d_["label"], last=d_["last"], days=d_["stale_days"], limit=d_["limit"])
                   for d_ in inv if d_["health"] == "stale"]
    warn_items = sorted([dict(key=d_["key"], label=d_["label"], last=d_["last"], expected=d_["expected"], behind=d_["behind"])
                         for d_ in inv if d_["health"] == "warn"], key=lambda x: (x["key"] != "SOX", -(x["behind"] or 0)))
    health_sum = HL.summary(inv, today)
    fallback = [w for w in data.warnings if "舊快取" in w]
    if fresh_items:
        warnings.append("資料過期：" + "、".join(f"{x['key']}（落後 {x['days']} 天，上限 {x['limit']}）" for x in fresh_items))
    if cur["week_lag_days"] > 10:
        warnings.append(f"最新分數日期 {cur['date']} 距今 {cur['week_lag_days']} 天，可能資料已過期")
    long_res = None
    lp = Path(out_dir or C.OUT) / "long_history.json"
    try:                                   # 長歷史檢驗(^IXIC 1971 起)：失敗不影響主流程，沿用上次結果
        import long_history as LH
        long_res = LH.compute(refresh)
        lp.parent.mkdir(parents=True, exist_ok=True)
        lp.write_text(json.dumps(long_res, ensure_ascii=False), encoding="utf-8")
    except Exception as e:  # noqa
        warnings.append(f"長歷史檢驗(^IXIC)更新失敗，沿用上次結果：{type(e).__name__}: {e}")
        if lp.exists():
            try:
                long_res = json.loads(lp.read_text(encoding="utf-8"))
            except Exception:  # noqa
                long_res = None
    ev = EV.evaluate(score, raw, fwd)        # 分數五等分 + MA10 基準對照 + 增量檢驗
    res = dict(
        meta=dict(version=C.VERSION, fresh=dict(items=fresh_items, warn=warn_items, summary=health_sum, fallback=fallback, price_last=wk_info["price_last_real"], week=wk_info), generated_iso=datetime.now(timezone.utc).isoformat(), max_age_days=C.REPORT_MAX_AGE_DAYS, generated=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), synthetic=data.synthetic, stale=False,
                  error=None, scheme=best, trials=n_trials, strategy_trials=strategy["trials"], warnings=warnings, n_weeks=int(len(wd)),
                  first_week=str(wd[0].date()), last_week=str(wd[-1].date()), splits=C.SPLITS),
        current=cur, signals=sig_rows, schemes=sch_out, backtest=bt, leverage=lev, curves=cd, grid=grid, events=evs,
        inventory=inv, weights_last=wlog.get(max(wlog)) if wlog else None, eval=ev, strategy=strategy, phase=phase, shadow=shadow, usd2x=usd2x, tw2=tw2)
    if long_res:
        res["long"] = long_res
    gen = res["meta"]["generated"]
    res["track"] = T.update(cur, fwd, wd, float(sox.iloc[-1]), gen, track_dir or C.TRACK, write=write_track and not data.synthetic)
    return clean(res)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--synthetic", action="store_true", help="用合成資料測試流程（數字無意義）")
    ap.add_argument("--refresh", action="store_true", help="強制重新下載")
    ap.add_argument("--simple", action="store_true", help="簡易報告：只顯示狀態、燈號、歷史分布，細節收合")
    ap.add_argument("--out", default=str(C.OUT))
    ap.add_argument("--track-dir", default=str(C.TRACK), help="驗證紀錄目錄（測試時請指到暫存資料夾）")
    ap.add_argument("--no-track", action="store_true", help="不寫入驗證紀錄（只讀取彙總）")
    ap.add_argument("--usd-log", action="store_true", help="把今天的 USD 目標艙位寫入 data/track/usd2x_log.csv（樣本外紀錄；GitHub 每個交易日中午與週任務都會寫）")
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    import report
    jp = out / "results.json"
    try:
        res = analyze(load_all(a.refresh, a.synthetic), a.track_dir, write_track=not a.no_track, refresh=a.refresh, out_dir=out, usd_log=a.usd_log)
        jp.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
        st = res["strategy"]
        print("OK 分數:", round(res["current"]["score"], 1), res["current"]["grade"]["label"], "| 主策略:", "持有" if st["held"] else "空手",
              f"(偏多 {st['bull_now']}/{st['n_now']}，進場需 ≥{st['need_entry']}、出場於 ≤{st['exit_max']})", "| 試驗數:", res["meta"]["trials"], "+", st["trials"])
    except Exception as e:  # 失敗：保留上次結果並標示過期
        traceback.print_exc()
        if not jp.exists():
            sys.exit("失敗且無上次結果可保留：" + str(e))
        res = json.loads(jp.read_text(encoding="utf-8"))
        m = res["meta"]
        if not m.get("stale"):      # 第一次失敗：記下「最後一次成功」的時間；連續失敗時沿用最早記下的那份，不會被覆蓋
            m["last_ok_generated"] = m.get("generated")
            m["last_ok_iso"] = m.get("generated_iso")
            m["last_ok_price_last"] = (m.get("fresh") or {}).get("price_last")
            m["failed_count"] = 0
        m["stale"] = True
        m["failed_count"] = int(m.get("failed_count") or 0) + 1
        m["failed_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        m["error"] = f"{type(e).__name__}: {e}"
        jp.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")     # 存回去：下次再失敗也能累計次數、保留最後成功時間
        print(f"⚠ 本次更新失敗，沿用 {m.get('last_ok_generated')} 的結果並標示過期（連續失敗 {m['failed_count']} 次）")
    res["meta"]["simple"] = bool(a.simple)
    report.render(res, out / "index.html")
    print("輸出:", out / "index.html")
    if res["meta"].get("stale"):
        sys.exit(2)          # 讓 BAT 知道「報告已產生但內容是舊的」
    wk_ = (res["meta"].get("fresh") or {}).get("week") or {}
    if wk_.get("status") == "gap":
        print("⚠ 價格資料缺漏：" + wk_.get("reason", ""))
        sys.exit(3)          # 報告已產生（以最後完整週為準），但該收的那一週資料沒抓到：讓 Actions 顯示失敗、寄通知


if __name__ == "__main__":
    main()
