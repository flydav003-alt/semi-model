"""提早出場研究（三）：分數有沒有價格以外的資訊（對照純價格移動停利）、分年代檢查、逐段明細。python research/exit_study3.py"""
# --- 核心模組（config、shadow…）在上一層；工作目錄固定在本資料夾，所以從哪裡執行都可以 ---
import os as _os, sys as _sys
from pathlib import Path as _P
_HERE_ = _P(__file__).resolve().parent
_sys.path.insert(0, str(_HERE_.parent)); _os.chdir(_HERE_)
import warnings; warnings.filterwarnings("ignore")
exec(open("exit_study2.py").read().split("base_net,base=run")[0])
base_net,base=run(e_main.astype(float)); b_leg=legstats(e_main.astype(float))
def cg(net,a,b):
    s=net.loc[a:b].dropna(); return float((1+s).prod()**(252/len(s))-1)
periods=[("1994-2004","1994-01-01","2004-12-31"),("2005-2012","2005-01-01","2012-12-31"),("2013-今","2013-01-01","2030-01-01")]
cands={
 "純價格 離段高≥8%":(rules["R4 價離段高≥8%(純移動停利)"],"價回到出場價+5%"),
 "純價格 離段高≥10%":(rules["R4 價離段高≥10%(純移動停利)"],"價回到出場價+5%"),
 "純價格 離段高≥12%":(rules["R4 價離段高≥12%(純移動停利)"],"價回到出場價+5%"),
 "分數掉≥10且價離高≥8%":(rules["R6 掉≥10分且價離段高≥8%"],"價回到出場價+5%"),
 "分數掉≥15且價離高≥10%":(rules["R6 掉≥15分且價離段高≥10%"],"價回到出場價+5%"),
 "分數≤60且價離高≥10%":(rules["R5 分數≤60且價離段高≥10%"],"價回到出場價+5%"),
}
rows=[dict(組合="基準(80進/45出)",再進場="-",年化=base["年化"],Sharpe=base["Sharpe"],回撤=base["回撤"],
   **{p:cg(base_net,a,b) for p,a,b in periods})]
nets={}
for nm,(f,rn) in cands.items():
    pos=machine2(f,REENT[rn]); net,p=run(pos); nets[nm]=(pos,net)
    ls=legstats(pos); d=[x-y for x,y in zip(ls,b_leg)]
    rows.append(dict(組合=nm,再進場=rn,年化=p["年化"],Sharpe=p["Sharpe"],回撤=p["回撤"],**{q:cg(net,a,b) for q,a,b in periods},段變好=sum(1 for x in d if x>0.005),段變差=sum(1 for x in d if x<-0.005)))
R=pd.DataFrame(rows); print(R.round(4).to_string(index=False)); R.to_csv("probe_study/exit_study3.csv",index=False,encoding="utf-8-sig")
# 逐段明細：分數掉≥10且價離高≥8% + 價回到出場價+5%
nm="分數掉≥10且價離高≥8%"; pos,net=nets[nm]; ls=legstats(pos)
print("\n逐段（%s｜再進場=價回到出場價+5%%）"%nm)
out=[]
for k,(a,ex) in enumerate(legs):
    seg=csv[a:ex+1]; pk=a+int(np.argmax(seg)); ps=pos.values
    cutw=[j for j in range(a,ex) if ps[j]>0 and ps[j+1]==0]
    first=wd[cutw[0]+1].date() if cutw else None
    out.append(dict(進場=str(wd[a].date()),段高=str(wd[pk].date()),基準出場=str(wd[ex].date()),基準段報酬=b_leg[k],規則段報酬=ls[k],差=ls[k]-b_leg[k],規則首次出場=str(first) if first else "-",
        首次出場價離高=(csv[cutw[0]+1]/csv[a:cutw[0]+2].max()-1) if cutw else np.nan,次數=len(cutw)))
print(pd.DataFrame(out).round(3).to_string(index=False))
