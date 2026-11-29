"""最新一週有沒有「收完」：模型是週模型，訊號只該在整週收盤後才算數。

為什麼要管：週資料用「每個 W-FRI 週的最後一個交易日」當該週收盤。若在週三跑，週三收盤會被當成這週的收盤，
分數、進出場可能因為半週資料翻轉，等到週五又翻回來。這裡把最新一週分成三種狀態：
  complete ：該週已走完，且價格資料涵蓋該週最後一個交易日 → 正常
  partial  ：現在還在這一週之內（週五收盤前）→ 最新一週不算數，判讀以上一個完整週為準
  gap      ：該週已走完，但價格資料少了該週最後的交易日（抓取失敗／快取過舊）→ 同樣不採用，並要求警示
純函式、不連網：python -c "import weekcheck"
"""
from __future__ import annotations
import pandas as pd
from dateutil.easter import easter

CLOSE_UTC_HOUR = 21.5          # 週五 21:30 UTC：美股冬令收盤(21:00 UTC)之後；夏令更早，一律視為已收盤


def _observed(d: pd.Timestamp) -> pd.Timestamp:
    """固定日期假日遇週六提前到週五、遇週日順延到週一（NYSE 規則；元旦遇週六不補休，另外處理）。"""
    if d.weekday() == 5:
        return d - pd.Timedelta(days=1)
    if d.weekday() == 6:
        return d + pd.Timedelta(days=1)
    return d


def nyse_closed_fridays(year: int) -> set:
    """該年「週五休市」的日子（只需要週五：週間休市不影響『該週最後交易日』的判斷）。"""
    days = {pd.Timestamp(easter(year)) - pd.Timedelta(days=2)}            # 耶穌受難日
    for m, d in ((7, 4), (12, 25), (6, 19)):                                # 獨立日、聖誕、六月節（含週六提前到週五）
        days.add(_observed(pd.Timestamp(year=year, month=m, day=d)))
    days.add(pd.Timestamp(year=year, month=1, day=1))                      # 元旦遇週五當日休；遇週六不補休
    return {x for x in days if x.weekday() == 4 and x.year == year}


def week_friday(d) -> pd.Timestamp:
    return pd.Timestamp(d).to_period("W-FRI").end_time.normalize()


def last_week_status(last_price_date, now_utc=None) -> dict:
    """依「最後一筆價格日」與現在時間，判斷該日所屬那一週是否收完。"""
    now = pd.Timestamp.utcnow().tz_localize(None) if now_utc is None else pd.Timestamp(now_utc)
    last = pd.Timestamp(last_price_date).normalize()
    fri = week_friday(last)
    close_at = fri + pd.Timedelta(hours=CLOSE_UTC_HOUR)
    base = dict(last_price_date=str(last.date()), week_end=str(fri.date()), now_utc=str(now.floor("min")))
    if now < close_at:
        return dict(base, status="partial", complete=False,
                    reason=f"{fri.date()} 這一週還沒走完（週五美股收盤後才算數），最新價格到 {last.date()}")
    if last >= fri or (fri in nyse_closed_fridays(fri.year) and last >= fri - pd.Timedelta(days=1)):
        return dict(base, status="complete", complete=True, reason="")
    # 該週已走完，但價格沒涵蓋週五（也不是週五休市）→ 資料缺漏
    return dict(base, status="gap", complete=False,
                reason=f"{fri.date()} 這一週已收盤，但價格資料只到 {last.date()}，缺該週最後的交易日（抓取失敗或快取過舊）")


def complete_cutoff(sox_index: pd.DatetimeIndex, now_utc=None):
    """回傳 (截止日, 狀態)：截止日＝最後一個「已收完」週的最後交易日；最新一週完整時就是最後一筆價格日。"""
    idx = pd.DatetimeIndex(sox_index).dropna().sort_values()
    st = last_week_status(idx[-1], now_utc)
    if st["complete"]:
        return idx[-1], st
    wk = idx.to_period("W-FRI")
    prev = idx[wk < wk[-1]]
    st["cutoff"] = str(prev[-1].date()) if len(prev) else None
    return (prev[-1] if len(prev) else idx[-1]), st
