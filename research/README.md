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
