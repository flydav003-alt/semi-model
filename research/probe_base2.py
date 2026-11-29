# --- 核心模組（config、shadow…）在上一層；工作目錄固定在本資料夾，所以從哪裡執行都可以 ---
import os as _os, sys as _sys
from pathlib import Path as _P
_HERE_ = _P(__file__).resolve().parent
_sys.path.insert(0, str(_HERE_.parent)); _os.chdir(_HERE_)
import sys, warnings; warnings.filterwarnings("ignore")
exec(open("probe_base.py").read().split('print("主策略')[0])
def show(name, tg, **kw):
    r, log = summarize(name, tg, **kw)
    print(f"\n### {name} {kw}\n  事件{r['trades']} 勝率{r['win']:.0%} 平均單筆{r['mean']:+.1%} 停損{r['stops']} 2013後{r['post13']} | 年化{r['cagr']:.1%}(Δ{r['d_cagr']:+.2%}) 回撤{r['mdd']:.1%}(Δ{r['d_mdd']:+.2%}) 2013後Δ{r['d_c13']:+.2%}")
    return r, log
tb = trigB(-0.25, -0.40)
rB, lB = show("B 築底 dd≤-25 深跌≤-40", tb, stop=0.20, size=0.5)
print(pd.DataFrame(lB).round(3).to_string(index=False))
rU, lU = show("A∪B", trigA | tb, stop=0.20, size=0.5)
# 留一法：逐一拿掉每筆事件，看 d_cagr 還剩多少
print("\n留一法（A∪B, stop20, size50）：拿掉該筆後的 年化Δ vs 主策略")
full = rU["d_cagr"]
for x in lU:
    t = (trigA | tb).copy()
    m = (t.index >= pd.Timestamp(x["entry"])) & (t.index < pd.Timestamp(x["exit"]))
    t[m] = False
    r, _ = summarize("loo", t, stop=0.20, size=0.5)
    print(f"  拿掉 {x['entry']}→{x['exit']} ({x['ret']:+.0%}): 年化Δ {r['d_cagr']:+.2%}（全部 {full:+.2%}）")
