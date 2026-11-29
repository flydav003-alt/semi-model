"""築底探單（X）與牛初探單（A）、主策略的進場組合回測。放在 semi_model/research/，python research/bottom_combo.py（只讀 data/cache）。
X：主策略空手 + 距52週高點≤-25% + 近26週最深≤-45% + 連續4週沒再創26週新低 + 離26週低點≤15%；停損20%、停損後8週不再進；主策略進場(≥80)後一律全倉。
A：shadow.py 的牛初探單（原樣：50%、停損12%、停損後可立即再觸發）。"""
# --- 核心模組（config、shadow…）在上一層；工作目錄固定在本資料夾，所以從哪裡執行都可以 ---
import os as _os, sys as _sys
from pathlib import Path as _P
_HERE_ = _P(__file__).resolve().parent
_sys.path.insert(0, str(_HERE_.parent)); _os.chdir(_HERE_)
import sys, warnings; warnings.filterwarnings("ignore")
exec(open("bottom_study.py").read().split("# 現行 A")[0])
mn = dd.rolling(26).min()
trigX = ((~held)&(dd<=-0.25)&(mn<=-0.45)&(F["lowage"]>=4)&(F["prem"]<=0.15)).fillna(False)
def sleeve(trig, size, stop=0.20, cooldown=8):
    tv=trig.values; out=np.zeros(n); inp=False; ep=None; cd=-99; log=[]
    for i in range(n):
        p=csv[i]
        if emv[i]>=1:
            if inp: log.append((ent,i,p/ep-1,"main"))
            inp=False; continue
        if inp and p<=ep*(1-stop): log.append((ent,i,p/ep-1,"stop")); inp=False; cd=i
        if (not inp) and tv[i] and i-cd>=cooldown: inp=True; ep=p; ent=i
        out[i]=size if inp else 0.0
    return pd.Series(out,index=wd), log
a_exp, a_log, _ = SH._probe(cs, dd, e_main, raw["D1_breadth"])        # 牛初探單（原樣，主策略持有時=1.0）
a_sl = pd.Series(np.where(e_main.values>=1, 0.0, a_exp.values), index=wd)
x50, lx50 = sleeve(trigX, 0.5); x100, lx100 = sleeve(trigX, 1.0)
mainv = (e_main.values>=1)
comb = lambda *s: pd.Series(np.where(mainv, 1.0, np.minimum(1.0, sum(si.values for si in s))), index=wd)
idx=sox.index; t0=score.first_valid_index()
def perf(e):
    net,ex=A.backtest(sox,A.weekly_to_daily(e,idx),C.MAIN_COST,start=t0); m=A.metrics(net,ex)
    c=lambda s: float((1+s.dropna()).prod()**(252/len(s.dropna()))-1)
    return dict(年化=m["cagr"],Sharpe=m["sharpe"],最大回撤=m["mdd"],年化2013後=c(net.loc["2013-01-01":]),年化2005後=c(net.loc["2005-01-01":]),在市比例=m["in_mkt"])
sc = {
 "0 主策略(80進/45出)": e_main.astype(float),
 "1 牛初探單 A 單獨(50%)": comb(a_sl),
 "2 築底探單 X 單獨 100%進場": comb(x100),
 "3 築底探單 X 50% → 主策略80分補滿": comb(x50),
 "4 築底探單 X 50% + 牛初探單 A 50%（疊加，任一或兩者）": comb(x50, a_sl),
}
rows=[]
for nm,e in sc.items():
    p=perf(e); rows.append(dict(組合=nm, **p))
P=pd.DataFrame(rows); b=P.iloc[0]
P["Δ年化"]=P.年化-b.年化; P["Δ回撤"]=P.最大回撤-b.最大回撤; P["Δ2013後"]=P.年化2013後-b.年化2013後
print(P.round(4).to_string(index=False)); P.to_csv("probe_study/combo_backtest.csv",index=False,encoding="utf-8-sig")
def fmt(lg): return [(str(wd[a].date()),str(wd[b].date()),round(r,3),w) for a,b,r,w in lg]
print("\nX 100% 逐筆:"); [print(" ",x) for x in fmt(lx100)]
print("X 50% 逐筆(同進出場，報酬同上):", len(lx50),"筆")
print("A 逐筆:"); [print(" ",(x['entry'],x['exit'],round(x['ret'],3),x['why'])) for x in a_log]
# 同時持有（X 與 A 同時在場）的週數
both=((x50.values>0)&(a_sl.values>0)&(~mainv)).sum(); print("\nX 與 A 同時在場週數:", int(both), " X 在場週數:", int(((x50.values>0)&(~mainv)).sum()), " A 在場週數:", int(((a_sl.values>0)&(~mainv)).sum()))
