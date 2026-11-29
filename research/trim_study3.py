"""週線破MA30減倉（預設50%），測試「加回條件」：各種均線、緩衝、確認週數、分數、距高點。python research/trim_study3.py（只讀 data/cache；需同資料夾 trim_study.py）"""
# --- 核心模組（config、shadow…）在上一層；工作目錄固定在本資料夾，所以從哪裡執行都可以 ---
import os as _os, sys as _sys
from pathlib import Path as _P
_HERE_ = _P(__file__).resolve().parent
_sys.path.insert(0, str(_HERE_.parent)); _os.chdir(_HERE_)
from pathlib import Path
HERE = Path(__file__).resolve().parent
exec(open(HERE / "trim_study.py", encoding="utf-8").read().split("base = perf(e_main)")[0])
base = perf(e_main)
c = cs.values; ser = pd.Series(c, index=idx)
w = np.nan_to_num(w30, nan=0.0); d = np.nan_to_num(dd, nan=0.0); s_ = np.nan_to_num(sv, nan=100.0)
trig = (w <= 0)                                   # 週收盤跌破 MA30（與 ③ 的 MA 部分相同：w30<=0）
def ma_above(n, buf=0.0): m = ser.rolling(n).mean().values; return np.nan_to_num(c > m * (1 + buf), nan=0).astype(bool)
def confirm(b, k): return pd.Series(b).rolling(k).min().fillna(0).astype(bool).values
ma30 = ser.rolling(30).mean().values; slope = np.nan_to_num(ma30 > np.roll(ma30, 4), nan=0).astype(bool)
cands = {"站回MA30（現行）": w > 0}
for n in (10, 13, 20, 26, 40, 52): cands[f"站上MA{n}"] = ma_above(n)
for b in (0.02, 0.05, 0.10): cands[f"站上MA30+{int(b*100)}%"] = ma_above(30, b)
for k in (2, 3, 4): cands[f"站回MA30連{k}週"] = confirm(w > 0, k)
cands["站回MA30且MA30上彎(4週)"] = (w > 0) & slope
for t in (50, 55, 60, 65, 70): cands[f"站回MA30且分數≥{t}"] = (w > 0) & (s_ >= t)
for x in (-0.10, -0.20): cands[f"站回MA30且距高點>{int(x*100)}%"] = (w > 0) & (d > x)
cands["站上MA20且站上MA30"] = ma_above(20) & (w > 0)
cands["站上MA20或站上MA30"] = ma_above(20) | (w > 0)
cands["分數回到≥80"] = s_ >= ENT
def run3(ok, cut, ex=45):
    lv, out = 0.0, []
    for i, s in enumerate(sv):
        if np.isnan(s): lv = 0.0
        elif lv == 0.0:
            if s >= ENT - 1e-9: lv = 1.0
        else:
            if s < ex - 1e-9: lv = 0.0
            elif lv == 1.0 and trig[i]: lv = 1 - cut
            elif lv < 1.0 and ok[i]: lv = 1.0
        out.append(lv)
    return pd.Series(out, index=idx)
rows = [dict(加回條件=k, 剪倉=cut, **perf(run3(v, cut))) for k, v in cands.items() for cut in (0.5, 0.75)]
R = pd.DataFrame(rows); R.to_csv(HERE / "probe_study" / "trim_study3.csv", index=False, encoding="utf-8-sig")
pd.set_option("display.width", 250); cols = ["加回條件", "剪倉", "cagr", "sharpe", "mdd", "since05", "since13", "oos20", "trades"]
print("主策略", {k: round(v, 4) for k, v in base.items()})
for cut in (0.5, 0.75): print(f"\n=== 剪{int(cut*100)}% ===\n" + R[R.剪倉 == cut].sort_values("cagr", ascending=False)[cols].round(4).to_string(index=False))
