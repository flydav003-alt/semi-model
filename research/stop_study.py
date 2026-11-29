"""探單停損掃描：牛初探單（S5）、築底探單（S6）各自測 停損 5%～50% 與不設停損。python research/stop_study.py（只讀 data/cache；需同資料夾 trim_study.py）"""
# --- 核心模組（config、shadow…）在上一層；工作目錄固定在本資料夾，所以從哪裡執行都可以 ---
import os as _os, sys as _sys
from pathlib import Path as _P
_HERE_ = _P(__file__).resolve().parent
_sys.path.insert(0, str(_HERE_.parent)); _os.chdir(_HERE_)
from pathlib import Path
HERE = Path(__file__).resolve().parent
exec(open(HERE / "trim_study.py", encoding="utf-8").read().split("base = perf(e_main)")[0])
import shadow as SH
base = perf(e_main)
cs_s = sox.reindex(wd); dd_s = cs_s / cs_s.rolling(52, min_periods=26).max() - 1
rows = []
for stop in (0.05, 0.08, 0.10, 0.12, 0.15, 0.20, 0.25, 0.30, 0.40, 0.50, 9.0):
    for nm, fn in (("牛初S5", lambda P: SH._probe(cs_s, dd_s, e_main, raw["D1_breadth"], P)), ("築底S6", lambda P: SH._bottom(cs_s, dd_s, e_main, P))):
        P = dict(SH.PROBE if nm == "牛初S5" else SH.BOTTOM, stop=stop)
        e, log, st = fn(P); r = perf(e)
        stops = [l for l in log if l["why"] == "停損"]
        rows.append(dict(策略=nm, 停損=("不設" if stop > 1 else f"{int(stop*100)}%"), 年化=r["cagr"], Sharpe=r["sharpe"], 回撤=r["mdd"], 起05=r["since05"], 停損次數=len(stops), 探單數=len(log),
                         停損平均虧損=(np.mean([l["ret"] for l in stops]) if stops else np.nan), 全部平均報酬=np.mean([l["ret"] for l in log])))
R = pd.DataFrame(rows); R.to_csv(HERE / "probe_study" / "stop_study.csv", index=False, encoding="utf-8-sig")
pd.set_option("display.width", 250); print("主策略", round(base["cagr"], 4), round(base["mdd"], 4))
for nm in ("牛初S5", "築底S6"): print("\n==", nm); print(R[R.策略 == nm].drop(columns="策略").round(4).to_string(index=False))
