# --- 核心模組（config、shadow…）在上一層；工作目錄固定在本資料夾，所以從哪裡執行都可以 ---
import os as _os, sys as _sys
from pathlib import Path as _P
_HERE_ = _P(__file__).resolve().parent
_sys.path.insert(0, str(_HERE_.parent)); _os.chdir(_HERE_)
import sys, warnings; warnings.filterwarnings("ignore")
exec(open("bottom_study.py").read().split("# 現行 A")[0])
trigA = ((br-br.shift(8))>=0.35).fillna(False)&(mind<-0.30).fillna(False)&(dd<-0.15).fillna(False)
def main_exit_after(i):
    j=i
    while j<n and emv[j]<1: j+=1
    if j>=n: return None,None
    k=j
    while k<n and emv[k]>=1: k+=1
    return j,(k if k<n else None)
def leg_table(trig, name):
    lg=sim(trig); rows=[]
    for k,t in enumerate(ti):
        ent=[x for x in lg if leg_of(x[0])==k]
        if not ent: rows.append(dict(leg=str(wd[t].date()), entry=None)); continue
        a,b,r,why=ent[0]
        mi,mx=main_exit_after(a)
        rows.append(dict(leg=str(wd[t].date()), entry=str(wd[a].date()), wk_vs_trough=a-t, prem_trough=csv[a]/csv[t]-1,
                         main_wk=(mi-a if mi is not None else None), ret_to_main=(csv[mi]/csv[a]-1 if mi is not None else None),
                         ride=(csv[mx]/csv[a]-1 if mx is not None else (csv[-1]/csv[a]-1 if mi is not None else None)), first=why))
    d=pd.DataFrame(rows); print(f"\n### {name}"); print(d.round(2).to_string(index=False)); return d
leg_table(trigA,"A 現行急彈")
cands = {
 "止跌4週|溢價≤25%|g-0.2/-0.45": rules["止跌4週|溢價≤25%|g-0.2/-0.45"],
 "10週均廣度4週升≥0.3且≥0.4|溢價≤40%|g-0.3/-0.45": rules["10週均廣度4週升≥0.3且≥0.4|溢價≤40%|g-0.3/-0.45"],
 "止跌4週+VIX退燒-25%|溢價≤40%|g-0.2/-0.45": rules["止跌4週+VIX退燒-25%|溢價≤40%|g-0.2/-0.45"],
 "D1廣度8週升≥0.1|溢價≤40%|g-0.2/-0.45": rules["D1廣度8週升≥0.1|溢價≤40%|g-0.2/-0.45"],
}
for nm,tg in cands.items(): leg_table(tg.fillna(False), nm)
