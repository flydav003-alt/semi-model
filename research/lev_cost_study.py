"""交易成本敏感度：單邊成本 10／25／50／100bp 下，現行策略的年化、最大回撤、Calmar 會掉多少。放 research/，python research/lev_cost_study.py
（連網抓 USD、00631L；失敗改用本機舊檔；合成模式只跑模擬欄）。

標的與策略（『現行』＝目前報告採用的設定；『對照』＝去掉日波動或更簡單的版本，看成本變高時日波動調節還划不划算）：
  SOX 1 倍   現行：混合＋週MA30減75%      對照：只用主策略 80/45（S0，進出各一次）
  USD 2 倍   現行：混合＋週MA30減75%＋日波動70%   對照：不加日波動／日波動50%       （模擬 SOX 2 倍 ＋ 真實 USD 並排）
  加權 1 倍  現行：混合＋週MA30減75%
  台股正2    現行：混合＋週MA30減75%（不加日波動）   對照：加日波動50%               （加權模擬 2 倍 ＋ 真實 00631L 並排）
成本＝每次艙位變動 × 單邊成本（bp）。台股實務：手續費約 14.25bp×折讓、ETF 證交稅 10bp（賣出）；美股 ETF 多半近 0～5bp 但有買賣價差，
USD 在台灣用複委託約 25～50bp（含手續費），因此 25／50bp 才是比較貼近的情境；100bp 是壓力測試。
輸出：每個標的 × 策略 × 成本的 年化／最大回撤／Calmar、相對 10bp 掉多少年化、每年換手（艙位變動合計）、損益兩平成本（年化掉到 0 的 bp 概估）。
"""
import numpy as np, pandas as pd
import lev_exit_study as LX, lev_variants_study as V, lev_daily_study as LD, lev_tw_study as T, lev_maxret_study as M
import config as C, analytics as A

OUT, data, t0, didx, SYNTH = LX.OUT, LX.data, LX.t0, LX.didx, LX.SYNTH
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 40); pd.set_option("display.max_rows", 300)
COSTS = (10, 25, 50, 100)
LINES = []


def say(s=""): print(s); LINES.append(s)


def mdd_of(net):
    eq = (1 + net.dropna()).cumprod(); return float((eq / eq.cummax() - 1).min())


def stat_series(net, e):
    n = net.dropna(); y = len(n) / 252
    eq = (1 + n).cumprod(); cagr = float(eq.iloc[-1] ** (1 / y) - 1); mdd = mdd_of(n)
    turn = float(e.diff().abs().fillna(0).sum() / y)
    return dict(年化=cagr, 最大回撤=mdd, Calmar=cagr / abs(mdd) if mdd else np.nan, 每年換手=turn)


def run_sim(exp_daily, L, bp):
    """SOX 模擬槓桿：與 LX.run 相同（T+1），只是成本可變。"""
    r = LX.lev_ret(L)
    e = exp_daily.reindex(didx, method="ffill").shift(C.EXEC_LAG).fillna(0.0)
    r, e = r.loc[t0:], e.loc[t0:]
    net = e * r - e.diff().abs().fillna(0) * bp / 1e4
    return stat_series(net, e)


def run_px(close, exp_daily, bp):
    """真實或模擬價格序列：用 A.backtest（與主流程同一套 T+1 與成本邏輯）。"""
    close = close.dropna(); start = max(t0, close.index[0] + pd.Timedelta(days=40))
    e = exp_daily.reindex(close.index, method="ffill")
    net, ex = A.backtest(close, e, bp, lev=1.0, start=start)
    ex = pd.Series(ex, index=net.index) if not isinstance(ex, pd.Series) else ex
    d = stat_series(net, e.loc[net.index[0]:].shift(C.EXEC_LAG).fillna(0.0))
    return d


def vs_px(close, tv): return M.vs_asset(close.dropna(), tv).reindex(didx, method="ffill")


BASE = LX.to_d(V.build(V.TWOR(0.75), LX.mix))
E_MAIN = LX.to_d(pd.Series(LX.mainv.astype(float), index=LX.wd))


def table(title, strategies, runner):
    rows = []
    for nm, e in strategies.items():
        ref = None
        for bp in COSTS:
            d = runner(e, bp)
            if ref is None: ref = d
            rows.append(dict(策略=nm, 成本bp=bp, **d, 年化比10bp=d["年化"] - ref["年化"], Calmar比10bp=d["Calmar"] - ref["Calmar"]))
    R = pd.DataFrame(rows)
    say("=" * 12 + f" {title} " + "=" * 12)
    say(R.round(3).to_string(index=False))
    # 損益兩平：用 10bp 與 100bp 年化線性外推
    for nm in strategies:
        s = R[R.策略 == nm].set_index("成本bp")
        slope = (s.loc[100, "年化"] - s.loc[10, "年化"]) / 90
        if slope < 0:
            say(f"  [{nm}] 每增加 10bp 成本，年化約少 {abs(slope) * 10 * 100:.2f} 個百分點；外推年化歸零的單邊成本約 {int(10 + s.loc[10, '年化'] / abs(slope))}bp")
    say("")
    return R


if __name__ == "__main__":
    ALL = {}
    # SOX 1 倍
    sox = LX.sox
    ALL["SOX 1倍"] = table("SOX 1 倍（現行：混合＋MA30減75%；對照：只用主策略）", {"現行 混合+MA30減75%": BASE, "對照 主策略80/45": E_MAIN}, lambda e, bp: run_px(sox, e, bp))
    # USD 2 倍：模擬
    v70, v50 = LD.vol_scale(2, 0.70, 20, 0.25), LD.vol_scale(2, 0.50, 20, 0.25)
    ALL["USD 2倍 模擬"] = table("USD 2 倍（模擬 SOX 2 倍，1995 起）", {"現行 日波動70%": BASE * v70, "對照 不加日波動": BASE, "對照 日波動50%": BASE * v50}, lambda e, bp: run_sim(e, 2, bp))
    usd = None if SYNTH else M.get("USD", "2006-01-01")
    if usd is not None:
        u70, u50 = vs_px(usd, 0.70), vs_px(usd, 0.50)
        ALL["USD 真實"] = table("USD 真實價格（2007 起）", {"現行 日波動70%": BASE * u70, "對照 不加日波動": BASE, "對照 日波動50%": BASE * u50}, lambda e, bp: run_px(usd, e, bp))
    # 加權與正2
    tw = data.raw_prices.get("TWII")
    if tw is not None and len(tw.dropna()) > 500:
        tw = tw.dropna()
        ALL["加權 1倍"] = table("加權指數 1 倍（現行：混合＋MA30減75%）", {"現行 混合+MA30減75%": BASE, "對照 主策略80/45": E_MAIN}, lambda e, bp: run_px(tw, e, bp))
        sim = (1 + (2 * tw.pct_change().fillna(0.0) - 0.025 / 252).clip(lower=-0.99)).cumprod()
        t50 = vs_px(sim, 0.50)
        ALL["正2 模擬"] = table("台股正2（加權模擬 2 倍，1997 起）", {"現行 不加日波動": BASE, "對照 日波動50%": BASE * t50}, lambda e, bp: run_px(sim, e, bp))
        if not SYNTH:
            r631 = M.get("00631L.TW", "2014-01-01")
            if r631 is not None:
                r631 = T.fix_split(r631.dropna()); t50r = vs_px(r631, 0.50)
                ALL["正2 真實"] = table("台股正2 真實 00631L（2014 起）", {"現行 不加日波動": BASE, "對照 日波動50%": BASE * t50r}, lambda e, bp: run_px(r631, e, bp))
    pd.concat([r.assign(標的=k) for k, r in ALL.items()]).to_csv(OUT / "lev_cost_study.csv", index=False, encoding="utf-8-sig")
    say("判讀：①現行策略在 25／50bp 下年化掉多少、Calmar 是否仍高於對照；②USD 的日波動調節換手高，若 50bp 下它的優勢消失，代表要改用較寬的係數級距或只在週頻調整；")
    say("③損益兩平 bp 遠高於實際成本，才算對成本不敏感。成本是單邊，進出各收一次。")
    (OUT / "lev_cost_study.txt").write_text("\n".join(LINES), encoding="utf-8")
