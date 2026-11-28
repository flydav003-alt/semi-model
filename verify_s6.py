"""驗證築底探單（影子策略 S6）：python verify_s6.py（只讀 data/cache）。
預期（深跌門檻 -40%）：歷史 7 次探單（1996-02-16 停損、1996-08-16、1998-10-02、2000-12-29、2001-08-17 停損、2003-02-07、2008-12-26），S6 年化約 16.2%、最大回撤約 -62.1%。"""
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
assert len(log) == 7 and sum(1 for l in log if l["why"] == "停損") == 2, "歷史探單應為 7 次、其中 2 次停損"
assert abs(s6["cagr"] - 0.1621) < 0.001 and abs(s6["mdd"] + 0.621) < 0.002, "績效與先前回測不一致"
print("OK：與先前回測一致")
