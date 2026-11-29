"""築底探單（B 規則）事後反推與掃描。放在 semi_model/research/，python research/probe_base.py（只讀 data/cache）。
B 規則：主策略空手 + 階段為『熊-築底』(確認階段) + 距52週高點 ≤ dd_max + 近26週曾深跌 ≤ mind_max → 以 size 探單；
        跌破進場價 stop 停損（停損後 cooldown 週內不再進）；主策略進場(分數≥80)後轉全倉。
A 規則＝shadow.py 的急彈探單。A∪B＝任一觸發即探單。全為事後挑選，不是樣本外。"""
# --- 核心模組（config、shadow…）在上一層；工作目錄固定在本資料夾，所以從哪裡執行都可以 ---
import os as _os, sys as _sys
from pathlib import Path as _P
_HERE_ = _P(__file__).resolve().parent
_sys.path.insert(0, str(_HERE_.parent)); _os.chdir(_HERE_)
import sys, warnings, itertools; warnings.filterwarnings("ignore")
exec(open("probe_study.py").read().split('print("probe trades')[0])
pd.set_option("display.width",250); pd.set_option("display.max_columns",40)
mind = dd.rolling(26).min()
br = raw["D1_breadth"]
idx = sox.index
def perf(e):
    net, ex = A.backtest(sox, A.weekly_to_daily(e, idx), C.MAIN_COST, start=score.first_valid_index())
    m = A.metrics(net, ex)
    def cg(n):
        n = n.dropna(); return float((1+n).prod()**(252/len(n))-1) if len(n)>250 else np.nan
    return dict(cagr=m["cagr"], sharpe=m["sharpe"], mdd=m["mdd"], c13=cg(net.loc["2013-01-01":]))
base = perf(e_main)

def probe(trig, stop=0.12, size=0.5, cooldown=8):
    out, log, inp, ep, ent, cd = [], [], False, None, None, -99
    for i, t in enumerate(cs.index):
        px = float(cs.iloc[i])
        if e_main.iloc[i] >= 1:
            if inp: log.append(dict(entry=str(ent.date()), exit=str(t.date()), ret=px/ep-1, why="轉主策略"))
            inp = False; out.append(1.0); continue
        if inp and px <= ep*(1-stop):
            log.append(dict(entry=str(ent.date()), exit=str(t.date()), ret=px/ep-1, why="停損")); inp=False; cd=i
        if (not inp) and trig.iloc[i] and (i-cd) >= cooldown:
            inp, ep, ent = True, px, t
        out.append(size if inp else 0.0)
    return pd.Series(out, index=cs.index), log

# A：急彈（現行）
trigA = ((br-br.shift(8))>=0.35).fillna(False) & (mind<-0.30).fillna(False) & (dd<-0.15).fillna(False)
def trigB(dd_max=-0.25, mind_max=-0.30, stage=("熊-築底",)):
    c = conf.reindex(cs.index)
    return (c.isin(stage) & (dd<=dd_max) & (mind<=mind_max)).fillna(False)

def summarize(name, trig, **kw):
    s, log = probe(trig, **kw); p = perf(s)
    r = [x["ret"] for x in log]
    return dict(rule=name, trades=len(log), win=np.mean([x>0 for x in r]) if r else np.nan, mean=np.mean(r) if r else np.nan,
                stops=sum(1 for x in log if x["why"]=="停損"), post13=sum(1 for x in log if x["entry"]>="2013-01-01"),
                cagr=p["cagr"], mdd=p["mdd"], c13=p["c13"], d_cagr=p["cagr"]-base["cagr"], d_mdd=p["mdd"]-base["mdd"], d_c13=p["c13"]-base["c13"]), log

print("主策略 年化%.1f%% 回撤%.1f%% 2013後%.1f%%"%(base["cagr"]*100, base["mdd"]*100, base["c13"]*100))
rowsum=[]
for nm, tg in (("A 急彈(現行)", trigA), ("B 築底 dd≤-25 深跌≤-30", trigB()), ("A∪B", trigA | trigB())):
    r, log = summarize(nm, tg); rowsum.append(r)
    if nm.startswith("B") or nm=="A∪B":
        print("\n逐筆 ", nm); print(pd.DataFrame(log).round(3).to_string(index=False))
R = pd.DataFrame(rowsum); print("\n", R.round(4).to_string(index=False))
R.to_csv("probe_study/base_rule_compare.csv", index=False, encoding="utf-8-sig")

# 掃描 B 與 A∪B
grid=[]
for dm, mm, stp, sz in itertools.product([-0.20,-0.25,-0.30,-0.35],[-0.25,-0.30,-0.35,-0.40],[0.12,0.15,0.20],[0.25,0.5]):
    tb = trigB(dm, mm)
    for nm, tg in (("B", tb), ("A∪B", trigA | tb)):
        r, _ = summarize(nm, tg, stop=stp, size=sz); grid.append(dict(dd_max=dm, mind_max=mm, stop=stp, size=sz, **r))
G = pd.DataFrame(grid); G.to_csv("probe_study/base_sweep.csv", index=False, encoding="utf-8-sig")
for nm in ("B","A∪B"):
    g = G[G.rule==nm]
    print(f"\n[{nm}] {len(g)}組：年化優於主策略 {int((g.d_cagr>0).sum())}；回撤較淺 {int((g.d_mdd>0).sum())}；2013後優於 {int((g.d_c13>0).sum())}；事件中位 {g.trades.median():.0f}；勝率中位 {g.win.median():.0%}；平均單筆中位 {g['mean'].median():+.1%}；d年化中位 {g.d_cagr.median():+.2%}；d回撤中位 {g.d_mdd.median():+.2%}")
    for col in ("dd_max","mind_max","stop","size"):
        print(g.groupby(col).agg(n=("trades","median"), win=("win","median"), d_cagr=("d_cagr","median"), d_mdd=("d_mdd","median"), d_c13=("d_c13","median"), 優=("d_cagr", lambda x:(x>0).mean())).round(4).to_string())
cur=G[(G.dd_max==-0.25)&(G.mind_max==-0.30)&(G.stop==0.12)&(G["size"]==0.5)]; print("\n基準參數:\n", cur.round(4).to_string(index=False))
