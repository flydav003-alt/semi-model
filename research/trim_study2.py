"""只用 ① MA30 出場當剪倉條件；剪倉後「距52週高點>X 且 週收盤站回MA30」就加回全倉；其餘（分數<出場線全出、≥80進場）同主策略。
python research/trim_study2.py（只讀 data/cache）。結果 probe_study/trim_study2.csv"""
# --- 核心模組（config、shadow…）在上一層；工作目錄固定在本資料夾，所以從哪裡執行都可以 ---
import os as _os, sys as _sys
from pathlib import Path as _P
_HERE_ = _P(__file__).resolve().parent
_sys.path.insert(0, str(_HERE_.parent)); _os.chdir(_HERE_)
import sys; from pathlib import Path
HERE = Path(__file__).resolve().parent
src = open(HERE / "trim_study.py", encoding="utf-8").read().split("base = perf(e_main)")[0]
exec(src)
base = perf(e_main)
w = np.nan_to_num(w30, nan=0.0); d = np.nan_to_num(dd, nan=0.0); s_ = np.nan_to_num(sv, nan=100.0)
def run2(thr, cut, ddx, exit_thr=45, ma=True):
    trig = (w < 0) & (s_ < thr)
    ok = (w > 0) if ma else np.ones(len(w), bool)
    if ddx is not None: ok = ok & (d > ddx)
    lv, out = 0.0, []
    for i, s in enumerate(sv):
        if np.isnan(s): lv = 0.0
        elif lv == 0.0:
            if s >= ENT - 1e-9: lv = 1.0
        else:
            if s < exit_thr - 1e-9: lv = 0.0
            elif lv == 1.0 and trig[i]: lv = 1 - cut
            elif lv < 1.0 and ok[i]: lv = 1.0
        out.append(lv)
    return pd.Series(out, index=idx)
rows = []
for thr, cut, ddx, ex in itertools.product((50, 55, 60, 65), (0.25, 0.5, 0.75, 1.0), (None, -0.10, -0.15, -0.20, -0.25, -0.30), (40, 45, 50)):
    if cut == 1.0 and ddx is not None: continue
    rows.append(dict(分數門檻=thr, 剪倉=cut, 加回距高點=ddx, 出場線=ex, **perf(run2(thr, cut, ddx, ex))))
R = pd.DataFrame(rows); R.to_csv(HERE / "probe_study" / "trim_study2.csv", index=False, encoding="utf-8-sig")
pd.set_option("display.width", 250)
c = ["分數門檻", "剪倉", "加回距高點", "出場線", "cagr", "sharpe", "mdd", "since05", "since13", "oos20", "trades"]
print("主策略", {k: round(v, 4) for k, v in base.items()})
print("\n你指定：①(<55)、加回=距高點>-20%且站回MA30、出場45"); print(R[(R.分數門檻 == 55) & (R.加回距高點 == -0.20) & (R.出場線 == 45)][c].round(4).to_string(index=False))
print("\n①(<55)、剪50%、出場45，改變加回的距高點門檻"); print(R[(R.分數門檻 == 55) & (R.剪倉 == .5) & (R.出場線 == 45)][c].round(4).to_string(index=False))
print("\n年化前12"); print(R.sort_values("cagr", ascending=False).head(12)[c].round(4).to_string(index=False))
print("\nSharpe前8"); print(R.sort_values("sharpe", ascending=False).head(8)[c].round(4).to_string(index=False))
print(f"\n{len(R)}組；年化高於主策略 {(R.cagr>base['cagr']).mean()*100:.0f}%；中位數 {R.cagr.median()*100:.1f}%")
