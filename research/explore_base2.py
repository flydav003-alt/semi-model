# --- 核心模組（config、shadow…）在上一層；工作目錄固定在本資料夾，所以從哪裡執行都可以 ---
import os as _os, sys as _sys
from pathlib import Path as _P
_HERE_ = _P(__file__).resolve().parent
_sys.path.insert(0, str(_HERE_.parent)); _os.chdir(_HERE_)
import sys, warnings; warnings.filterwarnings("ignore")
exec(open("explore_base.py").read().split("# 熊市谷底")[0])
low26=cs.rolling(26).min(); 
def lowage(i):  # 距26週低點幾週
    w=cs.iloc[max(i-25,0):i+1]; return int(len(w)-1-np.argmin(w.values))
mind=dd.rolling(26).min()
# 築底 run 起點（確認階段），且空手；兩次築底間隔>=4週才算新事件
starts=[]; last=-99
for i,t in enumerate(wd):
    if conf.iloc[i]=="熊-築底" and not held.iloc[i]:
        if i-last>=4 and (i==0 or conf.iloc[i-1]!="熊-築底"): starts.append(i)
        last=i
rows=[]
for i in starts:
    t=wd[i]; px=cs.iloc[i]
    # 之後主策略進場（分數>=80）的週數與當時價格
    fut=e_main.iloc[i:].values; wk=int(np.argmax(fut>=1)) if (fut>=1).any() else None
    j26=min(i+26,len(wd)-1)
    rows.append(dict(date=str(t.date()), dd=dd.iloc[i], mind26=mind.iloc[i], score=score.iloc[i], ds8=dsc.iloc[i], w30=w30.iloc[i], br=br.iloc[i], d8br=d8.iloc[i],
                     lowage=lowage(i), px_above_low=px/low26.iloc[i]-1, wk_main=wk,
                     main_px=(cs.iloc[i+wk]/px-1 if wk is not None else np.nan),
                     r13=(cs.iloc[min(i+13,len(wd)-1)]/px-1), r26=(cs.iloc[j26]/px-1),
                     minr26=(cs.iloc[i:j26+1]/px-1).min(), maxr26=(cs.iloc[i:j26+1]/px-1).max(), partial=(i+26>=len(wd))))
E=pd.DataFrame(rows); E.to_csv("probe_study/base_run_starts.csv",index=False,encoding="utf-8-sig")
print(E.round(2).to_string(index=False))
print("\n事件",len(E))
