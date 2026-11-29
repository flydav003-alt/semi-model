# --- 核心模組（config、shadow…）在上一層；工作目錄固定在本資料夾，所以從哪裡執行都可以 ---
import os as _os, sys as _sys
from pathlib import Path as _P
_HERE_ = _P(__file__).resolve().parent
_sys.path.insert(0, str(_HERE_.parent)); _os.chdir(_HERE_)
import sys, warnings; warnings.filterwarnings("ignore")
exec(open("bottom_study.py").read().split("# 現行 A")[0])
trigA = ((br-br.shift(8))>=0.35).fillna(False)&(mind<-0.30).fillna(False)&(dd<-0.15).fillna(False)
w30v = raw["A3_w30"].values
def trigX(k=4, cap=0.15, mg=-0.45, dg=-0.25):
    return ((~held)&(dd<=dg)&(mind<=mg)&(F["lowage"]>=k)&(F["prem"]<=cap)).fillna(False)
lgA=sim(trigA); exA,_=legs_extra(lgA)
def tot(trig): lg=sim(trig|trigA); ex,h=legs_extra(lg); return ex.sum(), int((ex>0).sum()), sum(1 for x in lg if x[3]=="stop"), len(lg)
print("=== 參數高原（A∪X 合計額外報酬；A 單獨=%.3f）dd≤-25%% ==="%exA.sum())
for mg in (-0.35,-0.40,-0.45,-0.50,-0.55):
    print(f"\n近26週最深 ≤ {mg:.0%}：列=止跌週數，欄=距26週低點溢價上限")
    caps=(0.10,0.15,0.20,0.25,0.30)
    tb=pd.DataFrame({f"{c:.0%}":[tot(trigX(k,c,mg))[0] for k in (3,4,5,6,8)] for c in caps}, index=[f"止跌{k}週" for k in (3,4,5,6,8)])
    print(tb.round(2).to_string())
# 逐段進場（建議參數）
K,CAP,MG=4,0.15,-0.45
tgX=trigX(K,CAP,MG); tgU=tgX|trigA
lgU=sim(tgU)
print("\n=== 建議規則 A∪X 逐筆（X=主策略空手+距高點≤-25%+近26週最深≤-45%+止跌≥4週+離26週低點≤15%）===")
rows=[]
for (a,b,r,why) in lgU:
    k=leg_of(a); t=ti[k] if k is not None else None
    srcs=("X" if tgX.values[a] else "")+("A" if trigA.values[a] else "")
    rows.append(dict(entry=str(wd[a].date()), 觸發=srcs, 離谷底週=(a-t if t is not None else None), 溢價_谷底=(csv[a]/csv[t]-1 if t is not None else None),
                     exit=str(wd[b].date()), ret=r, why=why))
print(pd.DataFrame(rows).round(3).to_string(index=False))
# 每段：X vs A 進場差
print("\n=== 每段：X 比 A 早幾週、便宜多少 ===")
for k,t in enumerate(ti):
    ea=[x for x in lgA if leg_of(x[0])==k]; ex_=[x for x in sim(tgX) if leg_of(x[0])==k]
    if ea and ex_:
        a=ea[0][0]; x=ex_[0][0]; print(f"{wd[t].date()}: A進 {wd[a].date()}(+{(csv[a]/csv[t]-1):.0%}) | X進 {wd[x].date()}(+{(csv[x]/csv[t]-1):.0%}) → 早{a-x}週，便宜{(csv[a]/csv[x]-1):.0%}")
    else: print(f"{wd[t].date()}: A {'有' if ea else '無'} | X {'有' if ex_ else '無'}")
# 進場時數值（那時候的參數）
print("\n=== X 觸發當週的數值 ===")
feat=pd.DataFrame(dict(dd=dd, mind26=mind, lowage=F["lowage"], prem=F["prem"], b10=F["b10"], b20=F["b20"], D1=br, D1_d8=br-br.shift(8), vfade=F["vfade"], vhigh=F["vhigh"], score=score, w30=raw["A3_w30"]))
fx=[wd[x[0]] for x in sim(tgX)]
print(feat.loc[fx].round(2).to_string())
print("\n目前(%s)："%wd[-1].date()); print(feat.iloc[-1].round(2).to_dict(), "X條件:", {"dd≤-25%":bool(dd.iloc[-1]<=-0.25),"mind≤-45%":bool(mind.iloc[-1]<=-0.45),"止跌≥4週":bool(F['lowage'].iloc[-1]>=4),"溢價≤15%":bool(F['prem'].iloc[-1]<=0.15)})
# 完整回測
def sim_exp(trig, stop=0.20, size=0.5, cooldown=8, scale=None):
    tv=trig.values; out=np.zeros(n); inp=False; ep=None; cd=-99; full=False
    for i in range(n):
        p=csv[i]
        if emv[i]>=1: inp=False; full=False; out[i]=1.0; continue
        if inp and p<=ep*(1-stop): inp=False; full=False; cd=i
        if (not inp) and tv[i] and i-cd>=cooldown: inp=True; ep=p; full=False
        if inp and scale is not None and (not full) and p>=ep*(1+scale) and (w30v[i]>0): full=True
        out[i]=(1.0 if full else size) if inp else 0.0
    return pd.Series(out,index=wd)
idx=sox.index; t0=score.first_valid_index()
def perf(e):
    net,ex=A.backtest(sox,A.weekly_to_daily(e,idx),C.MAIN_COST,start=t0); m=A.metrics(net,ex)
    c=lambda s: float((1+s.dropna()).prod()**(252/len(s.dropna()))-1)
    return dict(年化=m["cagr"],Sharpe=m["sharpe"],回撤=m["mdd"],年化2013後=c(net.loc["2013-01-01":]),年化2005後=c(net.loc["2005-01-01":]))
base=perf(e_main); rows=[dict(名稱="主策略",**base)]
for nm,tg,kw in [("A 現行(停損20%,50%)",trigA,{}),("A∪X 50% 停損20%",tgU,{}),("A∪X 50% 停損12%",tgU,dict(stop=0.12)),("A∪X 75% 停損20%",tgU,dict(size=0.75)),
                 ("A∪X 50%→+15%且站上MA30加滿",tgU,dict(scale=0.15)),("A∪X 50%→+25%且站上MA30加滿",tgU,dict(scale=0.25)),("X 單獨 50% 停損20%",tgX,{})]:
    rows.append(dict(名稱=nm,**perf(sim_exp(tg,**kw))))
P=pd.DataFrame(rows); P["Δ年化"]=P.年化-base["年化"]; P["Δ回撤"]=P.回撤-base["回撤"]; P["Δ2013後"]=P.年化2013後-base["年化2013後"]
print("\n=== 完整回測（SOX，T+1，成本10bp）==="); print(P.round(4).to_string(index=False))
P.to_csv("probe_study/bottom_final_backtest.csv",index=False,encoding="utf-8-sig"); feat.loc[fx].to_csv("probe_study/bottom_X_entry_values.csv",encoding="utf-8-sig")
