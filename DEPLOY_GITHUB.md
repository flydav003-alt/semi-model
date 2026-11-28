# GitHub 佈署重點
1. 倉庫根目錄 = 這個資料夾的內容（`.github/`、`docs/`、`data/`、`*.py`、`report_template.html`、`vendor/`、`requirements.txt` 都在最外層）。
2. 不要上傳：`.venv/`、`finmind_token.txt`、`logs/`（`.gitignore` 已排除）。
3. Settings → Pages → Deploy from a branch → `main` / `/docs`。
4. Actions → update-semiconductor-model → Run workflow（先手動跑一次）。
5. 網址：https://<帳號>.github.io/<倉庫名>/
