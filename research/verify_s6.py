"""驗證築底探單（影子策略 S6）：python research/verify_s6.py（只讀 data/cache）。
預期（深跌門檻 -40%、不設停損）：歷史 6 次探單（1996-08-16、1998-10-02、2000-12-29、2001-08-17、2003-02-07、2008-12-26，全部轉主策略），S6 年化約 17.2%、最大回撤約 -53.7%。"""
# --- 核心模組（config、shadow…）在上一層；工作目錄固定在本資料夾，所以從哪裡執行都可以 ---
import os as _os, sys as _sys
from pathlib import Path as _P
_HERE_ = _P(__file__).resolve().parent
_sys.path.insert(0, str(_HERE_.parent)); _os.chdir(_HERE_)
import warnings; warnings.filterwarnings("ignore")
exec(open("probe_study.py").read().split('print("probe trades')[0])
import shadow as SH
t0 = score.first_valid_index()
res = SH.compute(score, raw, sox, wd, e_main, t0)
s6 = [r for r in res["rows"] if r["key"] == "S6"][0]
cs = sox.reindex(wd); dd = cs / cs.rolling(52, min_periods=26).max() - 1
_, log, st = SH._bottom(cs, dd, e_main)
print("S6 年化 %.4f｜Sharpe %.3f｜最大回撤 %.4f" % (s6["cagr"], s6["sharpe"], s6["mdd"]))
for l in log: print(" ", l["entry"], "→", l["exit"], "%+.1f%%" % (l["ret"] * 100), l["why"])
print("目前狀態:", {k: st[k] for k in ("active", "deep_ok", "age_ok", "prem_ok", "mind", "lowage", "prem")})
assert len(log) == 6 and sum(1 for l in log if l["why"] == "停損") == 0, "歷史探單應為 6 次、無停損（不設停損）"
assert abs(s6["cagr"] - 0.1715) < 0.001 and abs(s6["mdd"] + 0.5365) < 0.002, "績效與先前回測不一致"
print("OK：與先前回測一致")
