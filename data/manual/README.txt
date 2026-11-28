這個資料夾現在是「選用」的。月資料預設自動抓取：
  tsmc_revenue   <- FinMind（可選環境變數 FINMIND_TOKEN 提高額度）
  pmi_new_orders / pmi_inventory <- FRED（Philly Fed 與 Empire State 兩個區域調查取平均，代理 ISM）
  sia_wsts       <- FRED 美國半導體及電子零組件工業生產（代理，非 SIA/WSTS 全球銷售）
想用自己的資料覆蓋，放同名 CSV：sia_wsts.csv tsmc_revenue.csv pmi_new_orders.csv pmi_inventory.csv
欄位：period(2026-10), value, release_date(實際公布日 YYYY-MM-DD)。至少 24 筆。
