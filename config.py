"""全域設定。所有「事先固定」的切分點、參數都放這裡，回測後不得為了好看而改。"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "data" / "cache"
MANUAL = ROOT / "data" / "manual"
VERSION = "V1.25.2"             # 報告標題旁的版號；改版時只改這裡
OUT = ROOT / "docs"
TRACK = ROOT / "data" / "track"      # 每週驗證紀錄（預測存檔），要提交進 git 才不會遺失

# ---------- 資料來源 ----------
YAHOO = {
    "SOX": "^SOX", "SMH": "SMH", "SOXX": "SOXX", "XSD": "XSD",
    "SPX": "^GSPC", "NDX": "^IXIC", "QQQ": "QQQ",
    "NVDA": "NVDA", "TSM": "TSM", "AVGO": "AVGO", "AMD": "AMD", "MU": "MU",
    "ASML": "ASML", "AMAT": "AMAT", "LRCX": "LRCX", "KLAC": "KLAC",
    "TWII": "^TWII", "TSMC_TW": "2330.TW", "T0050": "0050.TW",
    "DXY": "DX-Y.NYB", "VIX": "^VIX", "USDTWD": "TWD=X",
}
FRED = {
    "DGS10": "DGS10", "DGS2": "DGS2", "T10Y2Y": "T10Y2Y", "DFII10": "DFII10",
    "DFF": "DFF", "HY_OAS": "BAMLH0A0HYM2", "NFCI": "NFCI",
}
# FRED 實際可用時間落差（天）：避免前視偏誤。NFCI 週五資料要到下週三才公布。
FRED_LAG_DAYS = {"NFCI": 5, "DGS10": 1, "DGS2": 1, "T10Y2Y": 1, "DFII10": 1, "DFF": 1, "HY_OAS": 1}

# 資料新鮮度上限（天）：超過即在報告頂端顯示紅色「資料過期」。日資料含週末/假日緩衝；月資料以「公布日」起算，
# 約一個月一筆 + 緩衝。沒列到的序列用 DEFAULT_FRESH_DAYS。
FRESH_LIMIT_DAYS = {"NFCI": 14, "sia_wsts": 55, "tsmc_revenue": 45, "pmi_new_orders": 45}
DEFAULT_FRESH_DAYS = 7
REPORT_MAX_AGE_DAYS = 8     # 報告本身超過幾天沒重新產生（例如 GitHub Actions 失敗）就在頁面頂端警示

# 資料健康度（health.py）用的顯示名稱
DATA_LABELS = {
    "SOX": "費城半導體 SOX（預測目標）", "SMH": "半導體 ETF SMH", "SOXX": "半導體 ETF SOXX", "XSD": "等權重半導體 XSD",
    "SPX": "標普 500", "NDX": "那斯達克 100", "QQQ": "QQQ", "NVDA": "輝達", "TSM": "台積電 ADR", "AVGO": "博通",
    "AMD": "超微", "MU": "美光", "ASML": "ASML", "AMAT": "應材", "LRCX": "科林研發", "KLAC": "科磊",
    "TWII": "台灣加權指數", "TSMC_TW": "台積電 2330", "T0050": "元大台灣50", "DXY": "美元指數", "VIX": "VIX 恐慌指數",
    "USDTWD": "美元兌台幣", "DGS10": "美 10 年期殖利率", "DGS2": "美 2 年期殖利率", "T10Y2Y": "10Y－2Y 利差",
    "DFII10": "10 年期實質利率（TIPS）", "DFF": "聯邦基金利率", "HY_OAS": "高收益債利差", "NFCI": "芝加哥金融狀況指數（週）",
    "tsmc_revenue": "台積電月營收", "sia_wsts": "半導體產出（FRED 代理，非 WSTS 銷售額）", "pmi_new_orders": "製造業新訂單（費城＋紐約 Fed 代理）",
}

# 手動月資料：data/manual/<檔名>，欄位 period,value,release_date
MANUAL_FILES = {
    "sia_wsts": "sia_wsts.csv",                    # 全球半導體月銷售額（建議用 3 個月移動平均值的月序列）
    "tsmc_revenue": "tsmc_revenue.csv",            # 台積電月營收
    "pmi_new_orders": "pmi_new_orders.csv",        # PMI 新訂單分項（擴散指數，50 為榮枯線）
    "pmi_inventory": "pmi_inventory.csv",          # PMI 庫存分項（可選）
}
# ---------- 月資料自動來源（手動 CSV 仍可放進 data/manual/ 覆蓋同名序列）----------
# FRED 系列代碼我沒能在沙盒驗證：每組依序嘗試，第一個抓得到的就用；全部失敗則該序列略過並在報告警示。
AUTO_FRED_MONTHLY = {
    # 對應鍵: (顯示名稱, [候選 FRED 代碼...], 公布落差天數, 合併方式)
    "sia_wsts": ("美國半導體及電子零組件工業生產(代理 C1)", [["IPG3344S"]], 16),
    "pmi_new_orders": ("Philly Fed+Empire State 新訂單(代理 PMI)", [["NOCDFSA066MSFRBPHI", "NOCDISA066MSFRBPHI"], ["NOCDISA066MSFRBNY", "NOCDFSA066MSFRBNY"]], 3),
    # PMI 庫存(pmi_inventory)已移除自動抓取：FRED 網站可查但程式端讀不到，且只影響不在 CORE 的 C4_no_inv，對分數無影響。
    # 想要的話可自行放 data/manual/pmi_inventory.csv 覆蓋。
}
FINMIND_URL = "https://api.finmindtrade.com/api/v4/data"   # 可選：環境變數 FINMIND_TOKEN 提高額度
TSMC_LAG_DAYS = 10

# release_date 欄位留空時，以 period 月底 + 下列天數估算（並在報告標示「估計」）
DEFAULT_LAG_DAYS = {"sia_wsts": 42, "tsmc_revenue": 10,
                    "pmi_new_orders": 3, "pmi_inventory": 3}

# ---------- 回測設定（事先固定）----------
HORIZONS = (4, 8, 12, 26)
SPLITS = {"IS": ("1995-01-01", "2012-12-31"),
          "VAL": ("2013-01-01", "2019-12-31"),
          "OOS": ("2020-01-01", "2026-12-31")}
COST_BPS = (10, 30)       # 單邊成本（bp）
MAIN_COST = 10
N_BOOT = 1000
SEED = 7
LEV_FEE = 0.015           # 槓桿 ETF 年化費用/融資損耗（模擬 2 倍用）
HYSTERESIS = 3.0          # 曝險分級遲滯（分數）
EXEC_LAG = 2              # 真 T+1：週五收盤出訊號、下一交易日收盤成交（舊版為 1＝訊號日收盤成交，略樂觀）

# ---------- 主策略：二元進出場（v1.4）----------
# 2026-11 以 SOX 1994～2026 對「進場分數×出場分數」230 組網格回測選出（真 T+1、成本 10bp）：
# 進 >= STRAT_ENTRY 才持有，持有中跌破 STRAT_EXIT 即出清。年化 15.1%、Sharpe 0.70、最大回撤 -59%（買進持有 14.1%/0.54/-87%）。
# 注意：這是看完歷史才選的參數（230 次試驗），報告內附逐年 walk-forward 檢驗與高原圖，請以影子/實際追蹤紀錄為準。
STRAT_ENTRY = 80
STRAT_EXIT = 45
STRAT_GRID_STEP = 5       # 網格步距（分）

# 分數分級：(下限, 名稱, 星數, 顏色)
# 台股習慣：紅漲綠跌 → 牛＝紅、熊＝綠
GRADES = [(80, "強牛", 5, "#d1453b"), (65, "牛/擴張", 4, "#e8847b"),
          (50, "中性", 3, "#e0b73a"), (35, "修正/反彈", 2, "#7bb662"),
          (0, "熊", 1, "#2e9e5b")]
EXPO_LEVELS = [0.0, 0.25, 0.5, 0.75, 1.0]   # 對應分級由低到高
EXPO_THR = [35, 50, 65, 80]

# 預設採用的分數方案；若驗證期(VAL) IC 其他方案領先超過 SCHEME_SWITCH_MARGIN 才改用（事先固定的規則）
DEFAULT_SCHEME = "majority"   # 多數決：最簡單、強牛桶樣本足夠（使用者指定）
SCHEME_SWITCH_MARGIN = 0.05

# 進入分數/燈號的核心訊號（每個概念只取一個代表，避免重複計分）
CORE = ["A1_m10", "A3_w30", "A5_rs", "A7_vix",
        "B1_dxy", "B2_y10", "B4_ff", "B5_hy", "B5_nfci", "B8_y2",
        "C1_yoy", "C1_accel", "C3_accel", "C5_mu", "C6_eq",
        "D1_breadth", "D2_conc", "D3_groups"]
# 其他 AI 提案權重（庫存、CapEx 因無歷史序列不納入，剩餘權重自動重新正規化）
AI_WEIGHTS = {"A1_m10": 20, "A3_w30": 15, "A5_rs": 10, "C3_accel": 10, "C4_no_inv": 10,
              "C5_mu": 10, "C6_eq": 5, "B1_dxy": 5, "B5_nfci": 2.5, "B2_y10": 2.5}
# E1：N 個「獨立概念」訊號同時為多
E1_SET = ["A1_m10", "A5_rs", "B1_dxy", "B5_nfci", "D1_breadth", "C6_eq"]

STOCKS = ["NVDA", "TSM", "AVGO", "AMD", "MU", "ASML", "AMAT", "LRCX", "KLAC"]
GROUPS = {"設備": ["AMAT", "LRCX", "KLAC", "ASML"], "晶圓代工": ["TSM"],
          "記憶體": ["MU"], "IC設計": ["NVDA", "AMD", "AVGO"]}

# 事件檢驗區間（近似，請用資料校正）
EVENTS = [("2000–2002 科技泡沫", "2000-03-01", "2002-10-31"),
          ("2008–2009 金融海嘯", "2007-10-01", "2009-03-31"),
          ("2011 歐債", "2011-04-01", "2011-10-31"),
          ("2018 Q4", "2018-09-01", "2018-12-31"),
          ("2020/3 疫情", "2020-02-01", "2020-04-30"),
          ("2022 升息熊市", "2021-12-01", "2022-10-31"),
          ("2025/4 關稅", "2025-02-01", "2025-06-30"),
          ("2026/10–11 回檔", "2026-09-15", "2026-11-26")]

# ---------- 可信度標籤（依「獨立事件數」；只衡量樣本夠不夠，不是預測準不準）----------
# 取「分數分級」與「四燈號組合」兩個狀態在 12 週的獨立事件數，取較小者。
CRED_OK = 20     # >= 此值：參考
CRED_WEAK = 8    # >= 此值：勉強；低於：不要當真

# 最新一週沒收完（週五美股收盤前）或價格缺漏時，是否整週不納入判讀（建議 True；週五收盤後跑時結果與以往完全相同）
DROP_INCOMPLETE_WEEK = True
