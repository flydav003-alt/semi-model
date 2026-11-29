"""FRED 代碼測試工具（在你自己的電腦執行；沙盒連不上 FRED，所以代碼必須由你這邊驗證）。

用法：
  python tools/fred_probe.py                     # 測 config.py 裡所有月資料候選代碼
  python tools/fred_probe.py IVCDFSA066MSFRBPHI IVCDISA066MSFRBNY   # 測你指定的代碼
判讀：
  OK         代碼存在且有資料，顯示筆數、起訖、最新值 → 可以放進 config.py
  HTTP 404/400  代碼不存在（多半是名字猜錯）→ 去 FRED 網站搜尋正確代碼
  HTTP 403/429  被擋或太頻繁（不是代碼錯）→ 等幾分鐘再試
  其他錯誤    網路問題
"""
# --- 核心模組（config、shadow…）在上一層；工作目錄固定在本資料夾，所以從哪裡執行都可以 ---
import os as _os, sys as _sys
from pathlib import Path as _P
_HERE_ = _P(__file__).resolve().parent
_sys.path.insert(0, str(_HERE_.parent))
import sys, io
import requests
import pandas as pd

URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={}"


def probe(sid):
    try:
        r = requests.get(URL.format(sid), timeout=30, headers={"User-Agent": "Mozilla/5.0"})
    except Exception as e:  # noqa
        return f"網路錯誤 {type(e).__name__}"
    if r.status_code != 200:
        return f"HTTP {r.status_code}（{'代碼不存在' if r.status_code in (400, 404) else '被擋/限流，非代碼問題' if r.status_code in (403, 429) else '未知'}）"
    try:
        df = pd.read_csv(io.StringIO(r.text), na_values=".")
        s = df.set_index(df.columns[0]).iloc[:, 0].dropna()
    except Exception as e:  # noqa
        return f"內容無法解析 {type(e).__name__}"
    if s.empty:
        return "代碼存在但沒有資料"
    return f"OK  {len(s)} 筆  {s.index[0]} ~ {s.index[-1]}  最新值 {s.iloc[-1]}"


def main():
    ids = sys.argv[1:]
    if not ids:
        import config as C
        for name, (_, groups, _) in C.AUTO_FRED_MONTHLY.items():
            for g in groups:
                ids += g
    seen = set()
    for sid in ids:
        if sid in seen:
            continue
        seen.add(sid)
        print(f"{sid:28s} {probe(sid)}")


if __name__ == "__main__":
    main()
