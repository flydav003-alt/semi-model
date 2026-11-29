"""以『真實股價走勢』定義的熊市築底：反推哪些條件能在築底期進場、並吃到後面一段。
放在 semi_model/research/，python research/bottom_study.py（只讀 data/cache）。全是事後反推（含 leave-one-bear-out 檢查）。"""
# --- 核心模組（config、shadow…）在上一層；工作目錄固定在本資料夾，所以從哪裡執行都可以 ---
import os as _os, sys as _sys
from pathlib import Path as _P
_HERE_ = _P(__file__).resolve().parent
_sys.path.insert(0, str(_HERE_.parent)); _os.chdir(_HERE_)
import sys, warnings, itertools, pickle; warnings.filterwarnings("ignore")
exec(open("probe_study.py").read().split('print("probe trades')[0])
pd.set_option("display.width",250); pd.set_option("display.max_columns",50)
D = data.daily
stk = [k for k in C.STOCKS if k in D.columns and D[k].notna().sum()>300]
px = pd.DataFrame({k: D[k].reindex(wd) for k in stk})
def share(cond, valid):
    cnt = valid.sum(axis=1); return (cond & valid).sum(axis=1).div(cnt).where(cnt>=4)
F = {}
ma10, ma20 = px.rolling(10,min_periods=10).mean(), px.rolling(20,min_periods=20).mean()
F["b10"] = share(px>ma10, ma10.notna()); F["b20"] = share(px>ma20, ma20.notna())
r13 = px/px.shift(13)-1; F["bmom"] = share(r13>0, r13.notna())
mn26 = px.rolling(26,min_periods=26).min(); F["nl"] = share(px<=mn26, mn26.notna())
F["nl_max8"] = F["nl"].rolling(8).max(); F["nl_rec4"] = F["nl"].rolling(4).max()
br = raw["D1_breadth"]
mind = dd.rolling(26).min()
F["lowage"] = cs.rolling(26).apply(lambda x: int(np.argmin(x[::-1])), raw=True)
F["prem"] = cs/cs.rolling(26).min()-1
F["c10"] = cs/cs.rolling(10).mean()-1; F["c20"] = cs/cs.rolling(20).mean()-1
vix = D["VIX"].reindex(wd); F["vfade"] = vix/vix.rolling(8).max()-1
F["vhigh"] = vix/vix.rolling(52).median()-1
d1 = {l: (br-br.shift(l)) for l in (4,8)}
n = len(wd); csv = cs.values; emv = e_main.values
# ---------- 熊市腿（以谷底分段）----------
T = pd.read_pickle("probe_study/troughs.pkl")
T = T[(~T.held_main) & (T.trough<"2026-01-01")]
troughs = [pd.Timestamp(x) for x in T.trough]
ti = [wd.get_loc(t) for t in troughs]
leg_bounds=[]; prev=-1
for k,i in enumerate(ti):
    leg_bounds.append((prev+1, i+26)); prev=i+26
def leg_of(i):
    for k,(a,b) in enumerate(leg_bounds):
        if a<=i<=b: return k
    return None
def sim(trig, stop=0.20, size=0.5, cooldown=8):
    tv = trig.values; log=[]; inp=False; ep=ent=None; cd=-99
    for i in range(n):
        p=csv[i]
        if emv[i]>=1:
            if inp: log.append((ent,i,p/ep-1,"main")); inp=False
            continue
        if inp and p<=ep*(1-stop): log.append((ent,i,p/ep-1,"stop")); inp=False; cd=i
        if (not inp) and tv[i] and i-cd>=cooldown: inp=True; ep=p; ent=i
    if inp: log.append((ent,n-1,csv[-1]/ep-1,"open"))
    return log
def legs_extra(log, size=0.5):
    ex=np.zeros(len(ti)); hit=np.zeros(len(ti),int); 
    for (a,b,r,w) in log:
        k=leg_of(a)
        if k is not None: ex[k]+=size*r; hit[k]+=1
    return ex, hit
gate_ok = lambda dg, mg: (dd<=dg)&(mind<=mg)&(~held)
rules={}
for dg,mg in [(-0.20,-0.35),(-0.30,-0.35),(-0.20,-0.45),(-0.30,-0.45)]:
    G = gate_ok(dg,mg).fillna(False)
    for cap in (0.15,0.25,0.40):
        pc = (F["prem"]<=cap)
        for k in (4,6,8,10,13):
            lo = (F["lowage"]>=k)
            base = G&pc&lo
            rules[f"止跌{k}週|溢價≤{cap:.0%}|g{dg}/{mg}"]=base
            for m in (10,20):
                rules[f"止跌{k}週+站上{m}週均|溢價≤{cap:.0%}|g{dg}/{mg}"]=base&(F[f"c{m}"]>0)
                for t in (0.4,0.5,0.6):
                    rules[f"止跌{k}週+{m}週均廣度≥{t}|溢價≤{cap:.0%}|g{dg}/{mg}"]=base&(F[f"b{m}"]>=t)
            for vf in (-0.25,-0.35):
                rules[f"止跌{k}週+VIX退燒{vf:.0%}|溢價≤{cap:.0%}|g{dg}/{mg}"]=base&(F["vfade"]<=vf)
        for th in (0.10,0.15,0.20,0.25,0.35):
            for l in (4,8):
                rules[f"D1廣度{l}週升≥{th}|溢價≤{cap:.0%}|g{dg}/{mg}"]=G&pc&(d1[l]>=th)
        for up in (0.2,0.3,0.4):
            rules[f"10週均廣度4週升≥{up}且≥0.4|溢價≤{cap:.0%}|g{dg}/{mg}"]=G&pc&((F["b10"]-F["b10"].shift(4))>=up)&(F["b10"]>=0.4)
        rules[f"恐慌退燒(新低股比例歸零)|溢價≤{cap:.0%}|g{dg}/{mg}"]=G&pc&(F["nl_max8"]>=0.5)&(F["nl_rec4"]==0)&(F["lowage"]>=4)
# 現行 A
trigA = ((br-br.shift(8))>=0.35).fillna(False)&(mind<-0.30).fillna(False)&(dd<-0.15).fillna(False)
rowsA=sim(trigA); exA,hA=legs_extra(rowsA)
res=[]; store={}
for nm,tg in rules.items():
    tg=tg.fillna(False)
    if tg.sum()==0: continue
    lg=sim(tg); ex,h=legs_extra(lg)
    st=sum(1 for x in lg if x[3]=="stop")
    store[nm]=(lg,ex,h)
    res.append(dict(rule=nm, trades=len(lg), stops=st, win=np.mean([x[2]>0 for x in lg]) if lg else np.nan, mean=np.mean([x[2] for x in lg]),
                    extra=ex.sum(), legs_pos=int((ex>0).sum()), legs_hit=int((h>0).sum()), worst_leg=ex.min()))
R=pd.DataFrame(res); R.to_pickle("probe_study/bottom_rules.pkl")
pickle.dump(dict(store=store, exA=exA, hA=hA, troughs=[str(t.date()) for t in troughs]), open("probe_study/bottom_store.pkl","wb"))
print("腿(熊市底)", [str(t.date()) for t in troughs])
print("現行A 各腿額外報酬(×倉位):", exA.round(3), "合計", exA.sum().round(3), "命中腿", int((hA>0).sum()), "正貢獻腿", int((exA>0).sum()))
print("規則數", len(R))
print(R.sort_values("extra",ascending=False).head(25).round(3).to_string(index=False))
