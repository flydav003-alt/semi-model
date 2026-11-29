"""牛初探單（影子策略 S5）事後階段型態統計。用法：把本檔放在 semi_model/research/research/，python research/probe_study.py（只讀 data/cache，不連網）。
階段＝phase.py 的 6 階段（確認階段，含 2 週確認）。2001-03 兩筆為同週停損後重新觸發，統計時合併為 1 個事件。"""
# --- 核心模組（config、shadow…）在上一層；工作目錄固定在本資料夾，所以從哪裡執行都可以 ---
import os as _os, sys as _sys
from pathlib import Path as _P
_HERE_ = _P(__file__).resolve().parent
_sys.path.insert(0, str(_HERE_.parent)); _os.chdir(_HERE_)
import sys, json, warnings
from pathlib import Path
HERE = Path(__file__).resolve().parent
warnings.filterwarnings("ignore")
sys.path.insert(0, str(HERE))
import numpy as np, pandas as pd
import config as C, analytics as A, model as M, phase as PH, shadow as SH
from data_layer import load_all
from signals import build_signals

data = load_all(False, False)
D = data.daily; sox = D["SOX"].dropna()
S = build_signals(data); raw, wd = S.raw, S.wd
fwd = A.forward_table(sox, wd, C.HORIZONS)
core = [k for k in C.CORE if k in raw.columns]
score = M.score_majority(raw, core)           # results.json 顯示 scheme=majority
e_main = M.exposure_binary(score)
cs = sox.reindex(wd)
dd = cs / cs.rolling(52, min_periods=26).max() - 1
rng26 = (cs.rolling(26).max() - cs.rolling(26).min()) / cs.rolling(26).mean()
tight = rng26 < rng26.expanding(104).quantile(0.25)
w30 = raw["A3_w30"]
held = e_main > 0
dsc = score - score.shift(8)
raw_st = PH._classify(score, held, dd, w30, tight, dsc)
conf, pnd, pc = PH._debounce(raw_st, PH.CONFIRM_WEEKS)
print("len wd",len(wd),"score",len(score),"e_main",len(e_main),"conf",len(conf), "same idx:", score.index.equals(wd))
conf = conf.reindex(wd)

s5, log, state = SH._probe(cs, dd, e_main, raw["D1_breadth"])
print("probe trades:", len(log), "win:", np.mean([x["ret"]>0 for x in log]), "mean:", np.mean([x["ret"] for x in log]))
pd.set_option("display.width", 250)
rows=[]
for x in log:
    e = pd.Timestamp(x["entry"])
    i = wd.get_loc(e)
    r=dict(entry=x["entry"], exit=x["exit"], why=x["why"], ret=x["ret"], score=score.iloc[i], dd=dd.iloc[i],
           state_at=conf.iloc[i])
    for h in (4,8,12,26):
        j=i+h
        r[f"st{h}"]= conf.iloc[j] if j < len(conf) else None
        r[f"fwd{h}"]= cs.iloc[j]/cs.iloc[i]-1 if j < len(cs) else np.nan
    # 之後 26 週內「首次轉入的階段序列」
    seq=[]; last=conf.iloc[i]
    for j in range(i, min(i+27, len(conf))):
        if pd.notna(conf.iloc[j]) and conf.iloc[j]!=last:
            last=conf.iloc[j]; seq.append(last)
    r["path26"]=" > ".join(seq)
    r["maxdd26"]= (cs.iloc[i:i+27]/cs.iloc[i]-1).min()
    r["max26"]= (cs.iloc[i:i+27]/cs.iloc[i]-1).max()
    # 轉主策略(分數>=80)用了幾週
    k = e_main.iloc[i:].values
    wk = int(np.argmax(k>=1)) if (k>=1).any() else None
    r["wk_to_main"]=wk
    rows.append(r)
df=pd.DataFrame(rows)
OUTD = HERE / "probe_study"; OUTD.mkdir(exist_ok=True)
df.to_csv(OUTD / "probe_events_raw.csv", index=False, encoding="utf-8-sig")
print(df[["entry","exit","why","ret","score","dd","state_at","st4","st12","st26","fwd12","fwd26","maxdd26","wk_to_main"]].to_string())
print(df[["path26"]].to_string())
print("asof", wd[-1], "last conf", conf.iloc[-1], "n weeks", len(wd))

print("\n================ 統計 ================")
ORDER = PH.ORDER
# 2001-03 的兩筆是同一段（停損後同週立刻重新觸發）→ 合併成一個事件
ev = df.copy()
ev = ev.drop(index=2).reset_index(drop=True)      # 保留第一筆 2001-03-23 的路徑；第二筆同一段
print("獨立事件數:", len(ev))
for h in (4,12,26):
    c = ev[f"st{h}"].value_counts()
    print(f"\n+{h}週 階段分布 (n={len(ev)}):")
    for k in ORDER:
        if c.get(k,0): print(f"  {k}: {c[k]}  {c[k]/len(ev):.0%}")
print("\n進場當週階段:", ev["state_at"].value_counts().to_dict())
print("\n到主策略進場(分數>=80)所需週數:", sorted(ev["wk_to_main"].tolist()), "median", np.median(ev["wk_to_main"]))
for lab, lo, hi in (("≤8週",0,8),("9~26週",9,26),(">26週",27,999)):
    n=((ev.wk_to_main>=lo)&(ev.wk_to_main<=hi)).sum(); print(f"  {lab}: {n}/{len(ev)}")
for h in (12,26):
    x=ev[f"fwd{h}"]; print(f"SOX 探單後{h}週: 勝率 {np.mean(x>0):.0%}  平均 {x.mean():+.1%}  中位 {x.median():+.1%}  最差 {x.min():+.1%}  最好 {x.max():+.1%}")
print("26週內最大回撤(自進場價):", ev["maxdd26"].round(3).tolist(), " 中位", round(ev.maxdd26.median(),3))
# 26週內有出現過的階段（曾到過）
seen = {k: sum(1 for p in ev["path26"] if k in p.split(" > ") or k==ev.loc[ev.path26==p,'state_at'].iloc[0]) for k in ORDER}
reach = {k: sum(1 for p in ev["path26"] if k in p.split(" > ")) for k in ORDER}
print("26週內曾轉入某階段(不含進場當週所在):", {k:f"{v}/{len(ev)}" for k,v in reach.items()})
# 轉入牛-主升 且 到達時間
# 基準：同為空手且距高點<-15%、近26週曾深跌>=30% 的所有週（不要求廣度回升），12/26週後階段分布
mind = dd.rolling(26).min()
base_mask = (~held) & (dd < -0.15) & (mind < -0.30)
base_idx = wd[base_mask.fillna(False).values]
print("\n基準(空手+距高點<-15%+近26週曾深跌>=30%) 週數:", len(base_idx))
def after(idx,h):
    out=[]
    for t in idx:
        j=wd.get_loc(t)+h
        if j<len(wd) and pd.notna(conf.iloc[j]): out.append(conf.iloc[j])
    return pd.Series(out).value_counts(normalize=True).reindex(ORDER).fillna(0)
for h in (12,26):
    b=after(base_idx,h); p=after([pd.Timestamp(x) for x in ev.entry],h)
    print(f"\n+{h}週 階段分布  基準 vs 探單")
    print(pd.DataFrame({"基準":b.round(2),"探單":p.round(2)}).to_string())
bf = {h: pd.Series([cs.iloc[wd.get_loc(t)+h]/cs.iloc[wd.get_loc(t)]-1 for t in base_idx if wd.get_loc(t)+h<len(wd)]) for h in (12,26)}
for h in (12,26): print(f"基準 SOX +{h}週: 勝率 {np.mean(bf[h]>0):.0%} 平均 {bf[h].mean():+.1%}")
# 早/晚期
ev["yr"]=pd.to_datetime(ev.entry).dt.year
print("\n2013前:", (ev.yr<2013).sum(), "2013後:", (ev.yr>=2013).sum())
print(ev[["entry","wk_to_main","ret","fwd12","fwd26"]].to_string())
