"""拉長歷史：用那斯達克綜合指數(^IXIC，1971 起)檢驗「價格+流動性 8 訊號」簡化版分數。

為什麼要做：^SOX 只到 1994-05。1971～1994 這段（含 1973-74 熊市、1987 股災）是原模型設計時
沒用來調參數的資料，可當作額外的樣本外檢驗。這不是完全乾淨的樣本外（人類對那段歷史有常識），
也不是半導體（當時那斯達克以科技/成長股為主），所以只能當輔助證據。

（v1.4 起 run_all.py 會自動呼叫本檔，不必再手動執行；以下僅供單獨除錯。）
用法：python long_history.py            # 第一次會下載 ^IXIC/^GSPC/DX-Y.NYB（需要連 Yahoo）
      python long_history.py --refresh  # 強制重新下載
結果：終端機印出報告，並寫入 docs/long_history.json（run_all.py 之後會自動放進報告）。
FRED 序列直接讀既有快取 data/cache/f_*.csv（不連網）。
"""
from __future__ import annotations
import argparse, json
import numpy as np
import pandas as pd
import config as C
import analytics as A
import model as M
import evaluate as EV
from data_layer import cached, fetch_yahoo
from signals import week_dates

LONG_START = "1970-01-01"
TICKERS = {"IXIC_L": "^IXIC", "SPX_L": "^GSPC", "DXY_L": "DX-Y.NYB"}
FALLBACK = {"IXIC_L": "NDX", "SPX_L": "SPX", "DXY_L": "DXY"}      # 抓不到長歷史時退回 1993 起（只為了讓流程能跑）
COLS = ["A1_m10", "A3_w30", "A5_rs", "B1_dxy", "B2_y10", "B4_ff", "B5_nfci", "B8_y2"]
LONG_SPLITS = {"1971–1994（原模型沒看過）": ("1971-01-01", "1994-12-31"), "1995–2012": ("1995-01-01", "2012-12-31"),
               "2013–2019": ("2013-01-01", "2019-12-31"), "2020 起": ("2020-01-01", "2026-12-31")}


def _read(p):
    return pd.read_csv(p, index_col=0, parse_dates=True).iloc[:, 0]


def load(refresh):
    warns, px, short = [], {}, False
    for key, tk in TICKERS.items():
        s = cached(f"y_{key}", lambda tk=tk: fetch_yahoo(tk, LONG_START), refresh, warns)
        if s is None or s.index[0] > pd.Timestamp("1985-01-01"):
            fb = C.CACHE / f"y_{FALLBACK[key]}.csv"
            if fb.exists():
                s, short = _read(fb), True
                warns.append(f"{key}: 沒有長歷史資料，改用 {FALLBACK[key]}（{s.index[0].date()} 起）")
        if s is None:
            raise SystemExit(f"缺少 {key}，無法執行：" + "; ".join(warns))
        px[key] = s
    fred = {}
    for k in ("DGS10", "DGS2", "DFF", "NFCI"):
        p = C.CACHE / f"f_{k}.csv"
        if not p.exists():
            warns.append(f"缺少 FRED 快取 f_{k}.csv，該訊號略過"); continue
        s = _read(p)
        s.index = s.index + pd.Timedelta(days=C.FRED_LAG_DAYS.get(k, 0))      # 與主程式相同的公布落差，避免前視
        fred[k] = s
    return px, fred, warns, short


def build(px, fred):
    ix = px["IXIC_L"].dropna()
    wd = week_dates(ix)
    D = pd.concat({"IX": ix, "SPX": px["SPX_L"], "DXY": px["DXY_L"], **fred}, axis=1, sort=True).sort_index().ffill(limit=7)
    wk = lambda col: D[col].reindex(wd)
    c = wk("IX")
    mc = ix.resample("ME").last()
    raw = {"A1_m10": (mc / mc.rolling(10).mean() - 1).reindex(wd, method="ffill"),
           "A3_w30": c / c.rolling(30).mean() - 1}
    r = c / wk("SPX")
    raw["A5_rs"] = r / r.rolling(26).mean() - 1
    x = wk("DXY")
    raw["B1_dxy"] = x.rolling(20).mean() / x - 1
    if "DGS10" in D: raw["B2_y10"] = -(wk("DGS10") - wk("DGS10").shift(13))
    if "DFF" in D: raw["B4_ff"] = 0.10 - (wk("DFF") - wk("DFF").shift(26))
    if "NFCI" in D: raw["B5_nfci"] = -(wk("NFCI") - wk("NFCI").shift(13))
    if "DGS2" in D: raw["B8_y2"] = -(wk("DGS2") - wk("DGS2").shift(4))
    return ix, wd, pd.DataFrame(raw, index=wd)


def compute(refresh=False):
    """回傳可直接放進 results.json['long'] 的 dict（已 clean）。供 run_all 與命令列共用。
    FRED 序列讀既有快取（run_all 會先把它們下載好）；^IXIC/^GSPC/DX-Y.NYB 長歷史自己下載並快取。"""
    from analytics import clean
    px, fred, warns, short = load(refresh)
    ix, wd, raw = build(px, fred)
    cols = [k for k in COLS if k in raw.columns]
    score = M.score_majority(raw, cols)
    fwd = A.forward_table(ix, wd, C.HORIZONS)
    ev = EV.evaluate(score, raw, fwd, splits=LONG_SPLITS)
    meta = dict(asset="^IXIC 那斯達克綜合指數", first=str(ix.index[0].date()), last=str(ix.index[-1].date()),
                score_start=ev["start"], signals=cols, n_weeks=int(len(wd)), short_history=short, warnings=warns,
                note="簡化版（價格+流動性 8 訊號，無景氣層與廣度層）；與正式分數不同，只用來檢驗『這類分數在更長歷史上有沒有分辨力』。")
    return clean(dict(meta=meta, eval=ev, splits={k: list(v) for k, v in LONG_SPLITS.items()}))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--out", default=str(C.OUT / "long_history.json"))
    a = ap.parse_args()
    out = compute(a.refresh)
    meta, ev, warns, short = out["meta"], out["eval"], out["meta"]["warnings"], out["meta"]["short_history"]
    cols = meta["signals"]
    from pathlib import Path
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")

    p = lambda v: "—" if v is None else f"{v*100:+.1f}%"
    print(f"資料：{meta['asset']}  {meta['first']} ~ {meta['last']}  訊號 {len(cols)} 個  分數起點 {meta['score_start']}")
    if short:
        print("⚠ 沒抓到 1993 年以前的資料（目前只有 1993 起），所以這次不是『拉長』。請確認能連 Yahoo 後加 --refresh 重跑。")
    for w in warns: print("  ·", w)
    e = ev["by_h"]["12"]
    print("\n12 週：分數五等分（只用過去資料分組，無前視）")
    print(f"{'組':<4}{'觀測':>6}{'獨立':>6}{'平均':>9}{'上漲率':>8}   90%CI")
    for i, g in enumerate(e["groups"]):
        ci = f"{p(g['ci'][0])} ~ {p(g['ci'][1])}" if g["ci"] else "—"
        print(f"Q{i+1:<3}{g['n']:>6}{g['indep']:>6}{p(g['mean']):>9}{(g['win'] or 0)*100:>7.0f}%   {ci}")
    sp = e["spread"]
    print(f"Q5−Q1 = {p(sp['diff'])}  90%CI {p(sp['ci'][0])} ~ {p(sp['ci'][1])}  單尾p={sp['p']:.3f}   IC={e['ic']:.3f}")
    print("\n各期間 Q5−Q1 / 站上MA10−跌破MA10（12週平均報酬差）")
    for k in LONG_SPLITS:
        s1, s2 = e["splits"].get(k), e["ma10"]["splits"].get(k)
        print(f"  {k:<14} 分數 {p(s1['diff']) if s1 else '樣本不足':>8}   MA10 {p(s2['diff']) if s2 else '樣本不足':>8}")
    print("\n" + "\n".join("· " + v for v in ev["verdict"]))
    print("\n已寫入", a.out)


if __name__ == "__main__":
    main()
