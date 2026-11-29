# --- 核心模組（config、shadow…）在上一層；工作目錄固定在本資料夾，所以從哪裡執行都可以 ---
import os as _os, sys as _sys
from pathlib import Path as _P
_HERE_ = _P(__file__).resolve().parent
_sys.path.insert(0, str(_HERE_.parent)); _os.chdir(_HERE_)
import sys, warnings; warnings.filterwarnings("ignore")
exec(open("explore_base.py").read().split("T=pd.DataFrame(rows)")[0])
T=pd.DataFrame(rows)
for tr in ["1996-07-19","1998-09-04","2001-09-28","2002-10-04","2004-09-03","2006-07-21","2008-11-21","2011-08-19","2022-10-14","2025-04-04"]:
    i=wd.get_loc(pd.Timestamp(tr)); print("\n=== 谷底",tr, "dd%.0f%%"%(dd.iloc[i]*100))
    out=[]
    for off in (-8,-4,0,2,4,6,8,10,12,16,20,26):
        j=i+off
        if j<0 or j>=len(wd): continue
        out.append(dict(wk=off, date=str(wd[j].date()), px_vs_low=cs.iloc[j]/cs.iloc[i]-1, dd=dd.iloc[j], score=score.iloc[j], ds8=dsc.iloc[j], w30=w30.iloc[j], br=br.iloc[j], d8br=d8.iloc[j], stage=conf.iloc[j], held=bool(held.iloc[j])))
    print(pd.DataFrame(out).round(2).to_string(index=False))
