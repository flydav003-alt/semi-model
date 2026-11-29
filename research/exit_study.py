"""主策略『提早出場』研究：分數跑上跑下有沒有可用的規律，能不能在牛尾提前離場而不是等分數≤45。
放在 semi_model/research/，python research/exit_study.py（只讀 data/cache）。主策略=80進/45出；改動只加『提早出場』，再進場仍需分數≥80。"""
# --- 核心模組（config、shadow…）在上一層；工作目錄固定在本資料夾，所以從哪裡執行都可以 ---
import os as _os, sys as _sys
from pathlib import Path as _P
_HERE_ = _P(__file__).resolve().parent
_sys.path.insert(0, str(_HERE_.parent)); _os.chdir(_HERE_)
import warnings, itertools; warnings.filterwarnings("ignore")
exec(open("probe_study.py").read().split('print("probe trades')[0])
pd.set_option("display.width",260); pd.set_option("display.max_columns",60)
emv=e_main.values; n=len(wd); csv=cs.values; sc=score.values.astype(float)
idx=sox.index; t0=score.first_valid_index()
def run(e):
    net,ex=A.backtest(sox,A.weekly_to_daily(e,idx),C.MAIN_COST,start=t0); m=A.metrics(net,ex)
    c=lambda s: float((1+s.dropna()).prod()**(252/len(s.dropna()))-1)
    return net, dict(年化=m["cagr"],Sharpe=m["sharpe"],回撤=m["mdd"],年化2013後=c(net.loc["2013-01-01":]),在市=m["in_mkt"])
# 基準各段
legs=[]; i=0
while i<n:
    if emv[i]>=1:
        j=i
        while j+1<n and emv[j+1]>=1: j+=1
        legs.append((i,min(j+1,n-1))); i=j+1
    else: i+=1
def machine(fire, reentry=lambda i,a: sc[i]>=80):
    pos=np.zeros(n); cut=False; a=None; smax=pmax=0; 
    for i in range(n):
        if emv[i]<1: cut=False; a=None; continue
        if a is None: a=i; smax=sc[i]; pmax=csv[i]
        smax=max(smax,sc[i]); pmax=max(pmax,csv[i])
        if cut:
            if reentry(i,a): cut=False
            else: continue
        if fire(i,a,smax,pmax): cut=True; continue
        pos[i]=1.0
    return pd.Series(pos,index=wd)
def below_run(i,a,t):  # 連續幾週分數<t（含本週）
    k=0
    while i-k>=a and sc[i-k]<t: k+=1
    return k
def zz(i,w=8):  # 近w週分數週變動絕對值平均
    s=sc[max(0,i-w):i+1]; return np.nanmean(np.abs(np.diff(s))) if len(s)>2 else 0
rules={}
for t in (50,55,60,65,70): rules[f"R1 分數≤{t}"]=lambda i,a,sm,pm,t=t: sc[i]<=t
for d in (15,20,25,30): rules[f"R2 較本段高點掉≥{d}分"]=lambda i,a,sm,pm,d=d: sm-sc[i]>=d
for t,k in ((75,3),(75,4),(75,6),(70,3),(70,4),(70,6),(65,2),(65,3),(65,4)): rules[f"R3 連{k}週<{t}"]=lambda i,a,sm,pm,t=t,k=k: below_run(i,a,t)>=k
for p in (0.08,0.10,0.12,0.15,0.18,0.20,0.25): rules[f"R4 價離段高≥{p:.0%}(純移動停利)"]=lambda i,a,sm,pm,p=p: csv[i]/pm-1<=-p
for t in (60,65,70):
    for p in (0.05,0.08,0.10): rules[f"R5 分數≤{t}且價離段高≥{p:.0%}"]=lambda i,a,sm,pm,t=t,p=p: sc[i]<=t and csv[i]/pm-1<=-p
for d in (10,15,20):
    for p in (0.05,0.08,0.10): rules[f"R6 掉≥{d}分且價離段高≥{p:.0%}"]=lambda i,a,sm,pm,d=d,p=p: (sm-sc[i]>=d) and csv[i]/pm-1<=-p
for z in (6,8,10):
    for t in (72,67): rules[f"R7 分數跳動≥{z}(8週均)且分數≤{t}"]=lambda i,a,sm,pm,z=z,t=t: zz(i)>=z and sc[i]<=t
base_net,base=run(e_main.astype(float))
def legstats(pos):
    # 各基準段內的報酬、與本段價格高點的出場距離
    net,_=run(pos); out=[]
    for a,ex in legs:
        r=(1+net.loc[wd[a]:wd[ex]].iloc[1:]).prod()-1 if ex>a else 0.0
        out.append(r)
    return out
b_leg=legstats(e_main.astype(float))
def exit_gap(pos):  # 本段最後一次由持有變空手時，價離段高多少（含基準的45出場）
    g=[]
    for a,ex in legs:
        seg=csv[a:ex+1]; pk=seg.max()
        ps=pos.values[a:ex+1]; last=None
        for k in range(len(ps)-1):
            if ps[k]>0 and ps[k+1]==0: last=k+1
        if last is None: last=len(ps)-1
        g.append(seg[last]/pk-1)
    return g
bg=exit_gap(e_main.astype(float)); print("基準：",{k:round(v,4) for k,v in base.items()},"｜各段出場價離段高 平均%.3f 中位%.3f"%(np.mean(bg),np.median(bg)))
rows=[]
for nm,f in rules.items():
    pos=machine(f); _,p=run(pos); ls=legstats(pos); g=exit_gap(pos)
    d=[x-y for x,y in zip(ls,b_leg)]
    sw=sum(1 for k in range(1,n) if pos.values[k]!=pos.values[k-1])//2
    rows.append(dict(規則=nm, 年化=p["年化"], 比基準=p["年化"]-base["年化"], 回撤=p["回撤"], 回撤差=p["回撤"]-base["回撤"], Sharpe=p["Sharpe"], 後2013=p["年化2013後"],
        在市=p["在市"], 進出次數=sw, 段內變好=sum(1 for x in d if x>0.005), 段內變差=sum(1 for x in d if x<-0.005), 出場離高中位=np.median(g), 最差一段少賺=min(d)))
R=pd.DataFrame(rows); R.to_csv("probe_study/exit_study.csv",index=False,encoding="utf-8-sig")
print(R.round(4).to_string(index=False))
print("\n共%d段（基準段）"%len(legs))
