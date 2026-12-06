## V1.23（USD 每日自動更新）
- 覆蓋這些檔案：`.github/workflows/update.yml`、`report_template.html`、`usd2x.py`、`run_all.py`、`config.py`、`README.md`、`DEPLOY_GITHUB.md`；新增 `research/daily_check_study.py`（可不傳）。`notify.py`、`shadow.py` 沒改。
- 不需要新增 Secrets／Variables。GitHub 專案要確認 Settings → Actions → General → Workflow permissions 是「Read and write」（原本就需要）。
- 覆蓋後到 Actions 手動執行一次 `update-semiconductor-model`（視同週任務，會寄一封信）；之後週二～週五台北中午自動跑日任務（不寄信），週六早上跑週任務（寄信）。
- 若你之前在本機跑過 `run_usd.bat`，本機的 `data/track/usd2x_log.csv` 請先 commit 並 push 上去，之後讓 GitHub 接手寫入，避免兩邊各寫一份衝突。
- GitHub 的排程偶爾會延遲數十分鐘，屬正常。

# GitHub 佈署重點
1. 倉庫根目錄 = 這個資料夾的內容（`.github/`、`docs/`、`data/`、`*.py`、`report_template.html`、`vendor/`、`requirements.txt` 都在最外層）。
2. 不要上傳：`.venv/`、`finmind_token.txt`、`logs/`（`.gitignore` 已排除）。
3. Settings → Pages → Deploy from a branch → `main` / `/docs`。
4. Actions → update-semiconductor-model → Run workflow（先手動跑一次）。
5. 網址：https://<帳號>.github.io/<倉庫名>/

## V1.22 更新（今日三件事、USD 紀錄檔、手機導覽列、股數換算）
- 覆蓋這些檔案：`report_template.html`、`run_all.py`、`usd2x.py`、`config.py`、`run_usd.bat`、`README.md`、`DEPLOY_GITHUB.md`；新增 `research/lev_cost_study.py`、`research/README.md`（可不傳）。
- GitHub 仍每週五跑一次，不加 `--usd-log`；`data/track/usd2x_log.csv` 由本機 `run_usd.bat` 產生，想保留紀錄就把它一併 commit 到 `data/track/`（GitHub 週更只會讀、不會改它）。
- 覆蓋後到 Actions 手動跑一次，確認報表導覽列第二個是「費城2倍USD」、頁面最上方有「今日三件事」。

## V1.21 更新（MA30 減 75%、費城2倍USD 分頁）
- 覆蓋這些檔案：`shadow.py`、`report_template.html`、`notify.py`、`run_all.py`、`config.py`、`README.md`、`DEPLOY_GITHUB.md`；新增 `usd2x.py`、`run_usd.bat`（`research/` 內新增的 lev 腳本可上可不上）。`.github/workflows/update.yml`、`requirements.txt` 不用改。
- 覆蓋後到 Actions 手動執行一次 `update-semiconductor-model`，確認報表導覽列出現「費城2倍USD」。
- GitHub 維持每週五執行一次；USD 每日請在本機雙擊 `run_usd.bat`（不會寫入每週驗證紀錄，只會多寫一個 `data/track/usd2x_log.csv`，不會和 GitHub 的驗證紀錄衝突）。本機產生的 `docs/index.html` 不要 commit 回 GitHub，以免覆蓋週報；要同步時先 `git pull` 再說。
