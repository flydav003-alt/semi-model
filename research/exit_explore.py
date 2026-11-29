# --- 核心模組（config、shadow…）在上一層；工作目錄固定在本資料夾，所以從哪裡執行都可以 ---
import os as _os, sys as _sys
from pathlib import Path as _P
_HERE_ = _P(__file__).resolve().parent
_sys.path.insert(0, str(_HERE_.parent)); _os.chdir(_HERE_)
import warnings; warnings.filterwarnings("ignore")
exec(open("probe_study.py").read().split('print("probe trades')[0])
import numpy as np, pandas as pd
pd.set_option("display.width",250); pd.set_option("display.max_columns",50)
emv=e_main.values; n=len(wd); csv=cs.values; sc=score.values
legs=[]; i=0
while i<n:
    if emv[i]>=1:
        j=i
        while j+1<n and emv[j+1]>=1: j+=1
        legs.append((i,j)); i=j+1
    else: i+=1
rows=[]
for a,b in legs:
    # b = last held week; exit week = b+1 (first week e_main=0) if exists
    ex=min(b+1,n-1); seg=csv[a:ex+1]; pk=a+int(np.argmax(seg))
    rows.append(dict(entry=str(wd[a].date()), peak=str(wd[pk].date()), exit=str(wd[ex].date()), 持有週=ex-a, 進到頂漲幅=csv[pk]/csv[a]-1,
        出場價離頂=csv[ex]/csv[pk]-1, 頂到出場週=ex-pk, 分數_進=sc[a], 分數_頂=sc[pk], 分數_出=sc[ex],
        頂後分數最低到=np.nanmin(sc[pk:ex+1]) , 出場報酬=csv[ex]/csv[a]-1, open=(b==n-1)))
L=pd.DataFrame(rows); print(L.round(3).to_string())
print("\n共",len(L),"段；出場價離頂 中位",L.出場價離頂.median().round(3)," 平均",L.出場價離頂.mean().round(3))
# 最近一段分數軌跡
print("\n分數最近60週:"); print(pd.Series(sc[-60:],index=wd[-60:].date).round(0).to_string())
