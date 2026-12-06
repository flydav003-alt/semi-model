# research/：一次性研究腳本

這裡是 V1.4～V1.11 期間做過的參數掃描與規則研究。**正式報表不會呼叫這裡的任何檔案**（`run_all.py`、`run_model.bat`、GitHub Actions 都只用上一層的核心模組），刪掉整個資料夾也不影響報表。

保留的原因：每個結論都能重現。需要回頭看「為什麼是 80/45、為什麼探單停損是這個數字」時，直接重跑就好。

## 怎麼跑
- 從哪個資料夾執行都可以：`python research/trim_study.py`。腳本會自己找到上一層的核心模組，並把工作目錄固定在 `research/`。
- 全部只讀 `data/cache`，不連網。
- 輸出都寫到 `research/probe_study/`（csv、txt、pkl）。
- 有些腳本會讀同資料夾的另一支：`bottom_*`、`exit_explore`、`explore_*`、`probe_base*` 會載入 `probe_study.py`；`exit_study3` → `exit_study2` → `exit_study`；`stop_study`、`trim_study2/3` 要用 `trim_study.py`。搬動時請整批一起搬。

## 依主題
| 主題 | 腳本 | 結論（已寫進 config.py／shadow.py／主 README） |
|---|---|---|
| 提早出場：分數起伏能不能提前離場 | `exit_explore`、`exit_study`、`exit_study2`、`exit_study3` | 只看分數的規則全輸給原本的 45 分出場；有改善的組合來自價格移動停利，分數沒有額外資訊。主策略 80/45 不變 |
| MA30 減倉與加回條件 | `trim_study`、`trim_study2`、`trim_study3` | 破 MA30 減倉 50%（附加條款 ①）：年化 16.1%、最大回撤 −48.1%。26 種加回條件差異在 ±0.1 個百分點內，取最簡單的「站回 MA30」 |
| 探單停損 | `stop_study` | 牛初探單 15%、築底探單不設停損 |
| 牛初探單（S5） | `probe_study`、`probe_sweep` | 事後階段型態統計與參數掃描 |
| 築底探單（S6） | `probe_base`、`probe_base2`、`explore_base`、`explore_base2`、`explore_trace`、`bottom_study`、`bottom_legs`、`bottom_union`、`bottom_combo`、`bottom_final`、`bottom_sweep`、`bottom_grid`、`verify_s6` | 深跌門檻 −40%、止跌 ≥4 週、離低點 ≤15%。歷史只有 6～7 筆，只當影子策略；`verify_s6` 用來確認改動後預期值沒變 |

| 混合探單＋MA30（V1.17 主要執行策略） | `hybrid_probe` | 築底＋牛初先到先吃 50%、另一探單或主策略 80 補滿、45 出場、可搭配 MA30 減倉。年化 20.2%／回撤 −40.0%；輸出圖與 csv 在 `hybrid_out/` |

## 注意
這些研究的共同限制已寫在主 README：參數是看過歷史後挑的，年化差距多半分不出是真優勢還是挑出來的。**新增任何規則都算一次新試驗**，要計入多重檢定與 Deflated Sharpe。

## 槓桿 ETF（USD 2 倍／SOXL 3 倍）研究（2026-12，尚未納入正式報表）
用 SOX 日報酬模擬槓桿 ETF（扣管理費與 (倍數−1)×聯邦基金利率），不是真實 USD／SOXL 成交價。執行：`python research/<檔名>.py`
| 腳本 | 內容 |
|---|---|
| `lev_exit_study.py` | 出場調整：較高出場分數、槓桿 ETF 自身停損、SOX 日線、SOX 回落減倉、波動調節（每日版與每週版）。三支共用此檔的函式。2026-12-05 修正：每週版波動調節原本偷看同週週五資料，已改為週一到週四沿用上週五的值 |
| `lev_trim_study.py` | 持有中減倉：MA 長度、減倉幅度、階梯、分數版；可疊每週波動調節（需先確認 lev_exit_study 已是修正版） |
| `lev_daily_study.py` | 每日檢查版：每日波動調節（視窗、是否四捨五入）＋每日 MA 減倉／快跌減倉，附「每年調整次數」 |
輸出在 `research/probe_study/lev_*_study.csv／.txt`。每多一組規則就是多一次試驗，請以 VAL／OOS 為準。
| `lev_final_study.py` | 最終驗證：A 真實 USD／SOXL（Yahoo）對照模擬並直接回測；B 同一套規則用在 1 倍 SOX 與加權指數；C 把 2、3 倍年化拆成毛報酬／費用與融資／交易成本／波動損耗。需連網（A 部分） |
| lev_variants_study.py | 槓桿四種結構比較、加權指數 MA30 減 50/75/100%、崩盤訊號事件檢驗與疊加回測 |
| lev_cap_study.py | 2 倍曝險上限（100/75/50%）× 日波動目標 60/70/80% |
| lev_tw_study.py | 混合+MA30減75%+日波動 用在 1 倍 SOX／加權指數／台股正2（真實 00631L＋加權模擬 2 倍） |
| lev_tw_cut_study.py | 加權指數：混合 vs 主策略 × MA30 減 0/50/75% × 有無日波動（1 倍與模擬 2 倍） |
| lev_tw2_vol_study.py | 台股正2 日波動參數搜尋（目標 35~70%、視窗 10/20/40/短長取大；真實 00631L ＋ 加權模擬 2 倍） |
| lev_cost_study.py | 交易成本敏感度：單邊 10／25／50／100bp 下 SOX／USD（模擬＋真實）／加權／正2 現行策略 vs 對照的年化、回撤、Calmar 變化與損益兩平成本 |
| lev_maxret_study.py | 純年化最大化：USD 日波動 70~100%/不加 × MA30 減 75/100%；台股正2 MA30 減 50/75/100%（真實＋模擬） |
