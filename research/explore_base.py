# --- 核心模組（config、shadow…）在上一層；工作目錄固定在本資料夾，所以從哪裡執行都可以 ---
import os as _os, sys as _sys
from pathlib import Path as _P
_HERE_ = _P(__file__).resolve().parent
_sys.path.insert(0, str(_HERE_.parent)); _os.chdir(_HERE_)
import sys, warnings; warnings.filterwarnings("ignore")
exec(open("probe_study.py").read().split('print("probe trades')[0])
import numpy as np, pandas as pd
pd.set_option("display.width",250); pd.set_option("display.max_columns",40)
br=raw["D1_breadth"]; d8=br-br.shift(8)
# 熊市谷底：dd<-25% 的群聚（dd回到>-10%才算分開），取最低點
b=(dd<-0.25).fillna(False)
clusters=[]; cur=None
for t in wd:
    if b[t]:
        if cur is None: cur=[t]
        else: cur.append(t)
    else:
        if cur is not None and dd[t]>-0.10:
            clusters.append(cur); cur=None
        elif cur is not None: cur.append(t)
if cur: clusters.append(cur)
rows=[]
for c in clusters:
    tr=cs.loc[c].idxmin(); i=wd.get_loc(tr)
    # 谷底前後 26 週內 conf 階段
    win=conf.iloc[max(i-26,0):i+27]
    # 谷底後 13/26 週報酬
    r13=cs.iloc[min(i+13,len(cs)-1)]/cs.iloc[i]-1; r26=cs.iloc[min(i+26,len(cs)-1)]/cs.iloc[i]-1
    # 首次 築底（確認）在谷底前後第幾週
    base_wk=[wd.get_loc(t)-i for t in conf.index[(conf=="熊-築底")] if abs(wd.get_loc(t)-i)<=26]
    rows.append(dict(trough=str(tr.date()), dd=dd[tr], start=str(c[0].date()), score=score[tr], breadth=br[tr], d8=d8[tr],
                     held_main=bool(held[tr]), stage=conf[tr], base_first=(min(base_wk) if base_wk else None), n_base=len(base_wk), r13=r13, r26=r26))
T=pd.DataFrame(rows); print(T.round(3).to_string())
T.to_pickle("probe_study/troughs.pkl")
