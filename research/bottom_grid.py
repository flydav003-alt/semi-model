"""築底探單：止跌週數 × 距52週高點 × 離26週低點溢價 × 深跌門檻 × 停損後冷卻 的組合回測。python research/bottom_grid.py（只讀 data/cache）。
指標＝疊加(築底50%+牛初50%)年化，與牛初單獨比。"""
# --- 核心模組（config、shadow…）在上一層；工作目錄固定在本資料夾，所以從哪裡執行都可以 ---
import os as _os, sys as _sys
from pathlib import Path as _P
_HERE_ = _P(__file__).resolve().parent
_sys.path.insert(0, str(_HERE_.parent)); _os.chdir(_HERE_)
import warnings, itertools; warnings.filterwarnings("ignore")
exec(open("bottom_combo.py").read().split("idx=sox.index")[0])
idx=sox.index; t0=score.first_valid_index()
def perf(e):
    net,ex=A.backtest(sox,A.weekly_to_daily(e,idx),C.MAIN_COST,start=t0); m=A.metrics(net,ex)
    c=lambda s: float((1+s.dropna()).prod()**(252/len(s.dropna()))-1)
    return m["cagr"],m["sharpe"],m["mdd"],c(net.loc["2013-01-01":])
A_cagr,_,A_mdd,_=perf(comb(a_sl)); print("牛初A單獨 年化 %.4f 回撤 %.4f"%(A_cagr,A_mdd))
def trig(mg,dg,k,cap): return ((~held)&(dd<=dg)&(mn<=mg)&(F["lowage"]>=k)&(F["prem"]<=cap)).fillna(False)
rows=[]
for mg,dg,k,cap,cd in itertools.product((-0.40,-0.45),(-0.15,-0.20,-0.25,-0.30,-0.35),(2,3,4,5,6,8),(0.10,0.15,0.20,0.30),(0,4,8,13)):
    x50,lg=sleeve(trig(mg,dg,k,cap),0.5,0.20,cd)
    c,s,m,c13=perf(comb(x50,a_sl))
    rows.append(dict(深跌=mg,距高點=dg,止跌週=k,溢價上限=cap,冷卻週=cd,次數=len(lg),停損=sum(1 for l in lg if l[3]=="stop"),
        疊加年化=c,比A多=c-A_cagr,回撤=m,回撤差=m-A_mdd,Sharpe=s,後2013=c13,最差單筆=min([l[2] for l in lg],default=np.nan)))
R=pd.DataFrame(rows); R.to_csv("probe_study/bottom_grid.csv",index=False,encoding="utf-8-sig")
pd.set_option("display.width",250)
print("總組合",len(R),"｜比A多>0 的比例 %.0f%%｜>+1pp %.0f%%"%((R.比A多>0).mean()*100,(R.比A多>1/100*1).mean()*100))
for col in ("止跌週","距高點","溢價上限","冷卻週","深跌"):
    g=R.groupby(col).agg(組合數=("次數","size"),次數中位=("次數","median"),停損中位=("停損","median"),比A多中位=("比A多","median"),比A多最高=("比A多","max"),比A多最低=("比A多","min"),回撤差中位=("回撤差","median"))
    print("\n--",col); print((g).round(4).to_string())
print("\n最好10組"); print(R.sort_values("比A多",ascending=False).head(10).round(4).to_string(index=False))
print("\n最差10組"); print(R.sort_values("比A多").head(10).round(4).to_string(index=False))
b=R[(R.深跌==-0.45)&(R.距高點==-0.25)&(R.止跌週==4)&(R.溢價上限==0.15)]; print("\n目前設定的冷卻週影響"); print(b.round(4).to_string(index=False))
