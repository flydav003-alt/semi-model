# --- 核心模組（config、shadow…）在上一層；工作目錄固定在本資料夾，所以從哪裡執行都可以 ---
import os as _os, sys as _sys
from pathlib import Path as _P
_HERE_ = _P(__file__).resolve().parent
_sys.path.insert(0, str(_HERE_.parent)); _os.chdir(_HERE_)
import sys, warnings; warnings.filterwarnings("ignore")
exec(open("bottom_study.py").read().split("# 現行 A")[0])
trigA = ((br-br.shift(8))>=0.35).fillna(False)&(mind<-0.30).fillna(False)&(dd<-0.15).fillna(False)
lgA=sim(trigA); exA,hA=legs_extra(lgA)
U=[]; ST={}
for nm,tg in rules.items():
    tg=tg.fillna(False)
    if tg.sum()==0: continue
    lg=sim(tg|trigA); ex,h=legs_extra(lg)
    ST[nm]=ex
    U.append(dict(rule=nm, trades=len(lg), stops=sum(1 for x in lg if x[3]=="stop"), win=np.mean([x[2]>0 for x in lg]), mean=np.mean([x[2] for x in lg]), extra=ex.sum(), legs_pos=int((ex>0).sum()), legs_hit=int((h>0).sum()), worst=ex.min()))
U=pd.DataFrame(U); U["d_vsA"]=U.extra-exA.sum()
U.to_pickle("probe_study/bottom_union.pkl")
print("A 單獨：合計 %.3f, 正貢獻腿 %d/10, 最差腿 %.3f"%(exA.sum(), (exA>0).sum(), exA.min()))
print("\nA∪X 共%d 組；優於 A 合計: %d 組；中位 d_vsA=%.3f"%(len(U),(U.d_vsA>0).sum(),U.d_vsA.median()))
fam = U.rule.str.split("|").str[0].str.replace(r"[0-9.\-≥%]+","",regex=True)
print(U.groupby(fam).agg(組數=("rule","size"), 優於A=("d_vsA",lambda x:(x>0).mean()), 中位d=("d_vsA","median"), 最大d=("d_vsA","max"), 中位停損=("stops","median")).round(3).to_string())
print("\n前15（A∪X 合計額外報酬）")
print(U.sort_values("extra",ascending=False).head(15).round(3).to_string(index=False))
# 留一熊市法
names=list(ST); M=np.array([ST[k] for k in names])      # rules x legs
print("\n=== Leave-one-bear-out：用其餘腿挑 A∪X 規則，看被留下的腿表現（與A單獨比）===")
tot_cv=0; tot_A=0
for b in range(len(ti)):
    tr=np.delete(M,b,axis=1).sum(axis=1)
    # 平手時偏好停損少：這裡只用訓練額外報酬
    best=int(np.argmax(tr)); te=M[best,b]
    tot_cv+=te; tot_A+=exA[b]
    print(f"留下 {str(wd[ti[b]].date())}: 選到『{names[best]}』 該腿 A∪X {te:+.3f} vs A {exA[b]:+.3f}")
print(f"合計: LOBO 選出的 A∪X {tot_cv:+.3f} vs A {tot_A:+.3f}")
