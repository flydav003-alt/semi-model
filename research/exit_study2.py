"""提早出場研究（二）：同一批出場規則，改用不同的『再進場』方式，檢查上一輪結果是不是被『再進場需≥80分』拖垮。python research/exit_study2.py"""
# --- 核心模組（config、shadow…）在上一層；工作目錄固定在本資料夾，所以從哪裡執行都可以 ---
import os as _os, sys as _sys
from pathlib import Path as _P
_HERE_ = _P(__file__).resolve().parent
_sys.path.insert(0, str(_HERE_.parent)); _os.chdir(_HERE_)
import warnings; warnings.filterwarnings("ignore")
src=open("exit_study.py").read().split("bg=exit_gap")[0]
exec(src)
def machine2(fire, reent):
    pos=np.zeros(n); cut=False; a=None; ci=None; smax=pmax=0
    for i in range(n):
        if emv[i]<1: cut=False; a=None; continue
        if a is None: a=i; smax=sc[i]; pmax=csv[i]
        smax=max(smax,sc[i]); pmax=max(pmax,csv[i])
        if cut:
            if reent(i,a,ci,smax,pmax): cut=False
            else: continue
        if fire(i,a,smax,pmax): cut=True; ci=i; continue
        pos[i]=1.0
    return pd.Series(pos,index=wd)
REENT={ "≥80分":lambda i,a,ci,sm,pm: sc[i]>=80,
        "≥70分":lambda i,a,ci,sm,pm: sc[i]>=70,
        "價回到出場價+5%":lambda i,a,ci,sm,pm: csv[i]>=csv[ci]*1.05,
        "價創段新高":lambda i,a,ci,sm,pm: csv[i]>=pm,
        "分數≥出場時+10且價>出場價":lambda i,a,ci,sm,pm: sc[i]>=sc[ci]+10 and csv[i]>csv[ci],
        "4週後無條件回補":lambda i,a,ci,sm,pm: i>=ci+4 }
pick=[k for k in rules if k.startswith(("R4 價離段高≥12","R4 價離段高≥15","R4 價離段高≥20","R6 掉≥10分且價離段高≥8","R6 掉≥15分且價離段高≥10","R3 連4週<65","R7 分數跳動≥10(8週均)且分數≤67","R5 分數≤60且價離段高≥10"))]
base_net,base=run(e_main.astype(float)); b_leg=legstats(e_main.astype(float))
print("基準",{k:round(v,4) for k,v in base.items()})
rows=[]
for nm in pick:
    for rn,rf in REENT.items():
        pos=machine2(rules[nm],rf); _,p=run(pos); ls=legstats(pos); d=[x-y for x,y in zip(ls,b_leg)]
        sw=sum(1 for k in range(1,n) if pos.values[k]!=pos.values[k-1])//2
        rows.append(dict(出場規則=nm,再進場=rn,年化=p["年化"],比基準=p["年化"]-base["年化"],回撤=p["回撤"],回撤差=p["回撤"]-base["回撤"],Sharpe=p["Sharpe"],後2013=p["年化2013後"],在市=p["在市"],進出=sw,段變好=sum(1 for x in d if x>0.005),段變差=sum(1 for x in d if x<-0.005)))
R=pd.DataFrame(rows); R.to_csv("probe_study/exit_study2.csv",index=False,encoding="utf-8-sig")
print(R.round(4).to_string(index=False))
print("\n比基準年化高的組合數：",int((R.比基準>0).sum()),"/",len(R),"；Sharpe高於基準：",int((R.Sharpe>base['Sharpe']).sum()),"；回撤比基準淺：",int((R.回撤差>0).sum()))
print(R.sort_values("Sharpe",ascending=False).head(8).round(4).to_string(index=False))
