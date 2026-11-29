"""築底探單「近26週最深跌幅」門檻掃描：-30%~-60%。其餘參數固定（距高點≤-25%、止跌≥4週、溢價≤15%、停損20%、停損後8週）。
放在 semi_model/research/，python research/bottom_sweep.py（只讀 data/cache）。"""
# --- 核心模組（config、shadow…）在上一層；工作目錄固定在本資料夾，所以從哪裡執行都可以 ---
import os as _os, sys as _sys
from pathlib import Path as _P
_HERE_ = _P(__file__).resolve().parent
_sys.path.insert(0, str(_HERE_.parent)); _os.chdir(_HERE_)
import warnings; warnings.filterwarnings("ignore")
src = open("bottom_combo.py").read()
exec(src.split("idx=sox.index")[0])
idx=sox.index; t0=score.first_valid_index()
def perf(e):
    net,ex=A.backtest(sox,A.weekly_to_daily(e,idx),C.MAIN_COST,start=t0); m=A.metrics(net,ex)
    c=lambda s: float((1+s.dropna()).prod()**(252/len(s.dropna()))-1)
    return dict(年化=m["cagr"],Sharpe=m["sharpe"],最大回撤=m["mdd"],年化2013後=c(net.loc["2013-01-01":]))
def trig_for(mg, dg=-0.25, k=4, cap=0.15):
    return ((~held)&(dd<=dg)&(mn<=mg)&(F["lowage"]>=k)&(F["prem"]<=cap)).fillna(False)
base=perf(e_main.astype(float)); A_only=perf(comb(a_sl))
print("主策略", {k:round(v,4) for k,v in base.items()}); print("牛初A單獨", {k:round(v,4) for k,v in A_only.items()})
rows=[]; evs={}
for mg in [-0.30,-0.325,-0.35,-0.375,-0.40,-0.425,-0.45,-0.475,-0.50,-0.55,-0.60]:
    tg=trig_for(mg); x50,l50=sleeve(tg,0.5)
    ent=[wd[a] for a,b,r,w in l50]; rets=[r for a,b,r,w in l50]
    stops=sum(1 for a,b,r,w in l50 if w=="stop")
    post13=sum(1 for e in ent if e>=pd.Timestamp("2013-01-01"))
    p_comb=perf(comb(x50,a_sl)); p_x=perf(comb(x50))
    rows.append(dict(深跌門檻=f"{mg:.1%}", X進場次數=len(l50), 其中2013後=post13, 停損次數=stops,
        X單筆平均=np.mean(rets) if rets else np.nan, X最差單筆=min(rets) if rets else np.nan,
        X在場週=int(((x50.values>0)&(~mainv)).sum()),
        X50單獨_年化=p_x["年化"], X50單獨_回撤=p_x["最大回撤"],
        疊加_年化=p_comb["年化"], 疊加_Sharpe=p_comb["Sharpe"], 疊加_回撤=p_comb["最大回撤"], 疊加_2013後=p_comb["年化2013後"],
        疊加比A多=p_comb["年化"]-A_only["年化"], 回撤差_vsA=p_comb["最大回撤"]-A_only["最大回撤"],
        目前深度達標=bool(mn.iloc[-1]<=mg), 目前止跌週=int(F["lowage"].iloc[-1])))
    evs[mg]=[(str(wd[a].date()),round(r,3),w) for a,b,r,w in l50]
R=pd.DataFrame(rows); pd.set_option("display.width",300); pd.set_option("display.max_columns",50)
print(R.round(4).to_string(index=False)); R.to_csv("probe_study/bottom_mg_sweep.csv",index=False,encoding="utf-8-sig")
for mg,e in evs.items(): print(f"\n門檻{mg:.1%} 逐筆：", e)
print("\n目前：近26週最深 %.1f%%，距52週高點 %.1f%%，止跌週 %d，離26週低點溢價 %.1f%%"%(mn.iloc[-1]*100, dd.iloc[-1]*100, F['lowage'].iloc[-1], F['prem'].iloc[-1]*100))
