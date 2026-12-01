"""驗證紀錄（live track record）與可信度標籤。

做兩件事：
1. 每次成功更新把「當時的分數、分級、燈號、歷史分布預測」存進 data/track/predictions.jsonl。**以「週」為單位只留一筆**
   （週一～週五為一週，同一週重跑會覆蓋）；週五美股收盤後（21:30 UTC）之前產生的紀錄標為「暫定」，不進結算與勝率彙總，
   等該週收盤後的正式紀錄覆蓋它。這樣不論每天跑或每週跑，每週都只有一筆正式紀錄。
   這份檔案要提交進 git（workflow 已加入），它是樣本外證據的唯一來源，弄丟就無法補。
2. 之後每次執行，用最新價格回頭「結算」：已滿 4/8/12/26 週的紀錄，計算實際報酬，與當時預測的上漲機率對照。
   結算用 analytics.forward_table（與回測相同：T 日收盤出訊號、T+1 進場），不另存結果，永遠由價格重算，不會被改寫。

刻意不做「歷史回補」：回補的分數是事後用已知參數重算的，不算樣本外；混進來會讓紀錄看起來比實際好。
"""
from __future__ import annotations
import json
from pathlib import Path
import pandas as pd
import config as C

HZ = (4, 8, 12, 26)
FILE = "predictions.jsonl"
WEEK_CLOSE_UTC_HOUR = 21.5     # 週五 21:30 UTC：美股冬令收盤(21:00 UTC)之後；夏令更早，一律視為已收盤


def week_key(asof) -> str:
    """資料日所屬的『週』（W-FRI：週六～週五）。同一週只留一筆。"""
    return str(pd.Timestamp(asof).to_period("W-FRI"))


def is_provisional(asof, generated: str) -> bool:
    """產生時間早於該週週五收盤後 → 暫定（那一週還沒走完，數字之後還會變）。
    generated 格式 'YYYY-MM-DD HH:MM UTC'；解析失敗時保守視為暫定。"""
    try:
        g = pd.Timestamp(str(generated).replace(" UTC", ""))
        fri = pd.Timestamp(asof).to_period("W-FRI").end_time.normalize()      # 該週週五 00:00
        return bool(g < fri + pd.Timedelta(hours=WEEK_CLOSE_UTC_HOUR))
    except Exception:  # noqa
        return True


# ---------- 可信度標籤 ----------
def credibility(cur: dict) -> dict:
    """依「獨立事件數」給標籤。取分數分級與燈號組合在 12 週的獨立事件數之較小者（較嚴格）。
    只衡量『樣本夠不夠』，不代表預測會準。"""
    def n12(k):
        s = (cur.get(k) or {}).get("12")
        return int(s["indep"]) if s else 0
    ng, npat = n12("stats_grade"), n12("stats_pattern")
    n = min(ng, npat)
    if n >= C.CRED_OK:
        lv, lab, col = "ok", "參考", "#2e9e5b"
    elif n >= C.CRED_WEAK:
        lv, lab, col = "weak", "勉強", "#e0b73a"
    else:
        lv, lab, col = "no", "不要當真", "#d1453b"
    return dict(level=lv, label=lab, color=col, n=n, n_grade=ng, n_pattern=npat,
                ok_thr=C.CRED_OK, weak_thr=C.CRED_WEAK)


# ---------- 存檔 ----------
def _compact(st):
    out = {}
    for h, s in (st or {}).items():
        out[h] = dict(win=s.get("win"), median=s.get("median"), indep=s.get("indep"), n=s.get("n"))
    return out


def make_record(cur: dict, sox_last: float, generated: str) -> dict:
    return dict(asof=cur["date"], week=week_key(cur["date"]), provisional=is_provisional(cur["date"], generated),
                generated=generated, score=cur["score"], grade=cur["grade"]["label"],
                pattern=cur["pattern"], exposure=cur.get("exposure"), scheme=cur.get("scheme"),
                cred=(cur.get("cred") or {}).get("label"), cred_n=(cur.get("cred") or {}).get("n"),
                flags=cur.get("flags"), shadow=cur.get("shadow"), exec=cur.get("exec"), sox_close=sox_last,
                pred_grade=_compact(cur.get("stats_grade")), pred_pattern=_compact(cur.get("stats_pattern")))


def load(track_dir) -> list[dict]:
    p = Path(track_dir) / FILE
    if not p.exists():
        return []
    rows = []
    for ln in p.read_text(encoding="utf-8").splitlines():
        ln = ln.strip()
        if ln:
            try:
                rows.append(json.loads(ln))
            except json.JSONDecodeError:
                pass          # 壞行略過，不讓整份紀錄失效
    for r in rows:                      # 舊紀錄（沒有 week／provisional 欄位）補上，不改動原始分數與預測
        r.setdefault("week", week_key(r["asof"]))
        r.setdefault("provisional", is_provisional(r["asof"], r.get("generated", "")))
    return sorted(rows, key=lambda r: r["asof"])


def save(track_dir, rows: list[dict]):
    d = Path(track_dir); d.mkdir(parents=True, exist_ok=True)
    (d / FILE).write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")


# ---------- 結算與彙總 ----------
def summarize(rows: list[dict], fwd: pd.DataFrame, wd) -> dict:
    out_rows, agg = [], {h: dict(n=0, hit=0, pred=[], ret=[]) for h in HZ}
    for r in rows:
        t = pd.Timestamp(r["asof"])
        prov = bool(r.get("provisional"))
        real = {}
        for h in HZ:
            v = fwd[f"r{h}"].get(t) if t in fwd.index else None
            real[str(h)] = None if (v is None or pd.isna(v)) else float(v)
            pw = (r.get("pred_grade", {}).get(str(h)) or {}).get("win")
            if real[str(h)] is not None and not prov:      # 暫定紀錄不進結算
                a = agg[h]; a["n"] += 1; a["hit"] += int(real[str(h)] > 0); a["ret"].append(real[str(h)])
                if pw is not None:
                    a["pred"].append(pw)
        out_rows.append(dict(asof=r["asof"], provisional=prov, grade=r["grade"], score=r["score"], pattern=r["pattern"], cred=r.get("cred"),
                             pred_win12=(r.get("pred_grade", {}).get("12") or {}).get("win"),
                             exec_exposure=(r.get("exec") or {}).get("exposure"), exec_action=(r.get("exec") or {}).get("action"),
                             due={str(h): str((t + pd.Timedelta(weeks=h)).date()) for h in HZ}, real=real))
    summ = {}
    for h, a in agg.items():
        summ[str(h)] = dict(n=a["n"], hit=(a["hit"] / a["n"]) if a["n"] else None,
                            pred=(sum(a["pred"]) / len(a["pred"])) if a["pred"] else None,
                            mean_ret=(sum(a["ret"]) / len(a["ret"])) if a["ret"] else None)
    final = [r for r in rows if not r.get("provisional")]
    return dict(n=len(final), n_provisional=len(rows) - len(final),
                first=final[0]["asof"] if final else None, last=final[-1]["asof"] if final else None,
                rows=out_rows[::-1][:16], summary=summ)


def update(cur: dict, fwd: pd.DataFrame, wd, sox_last: float, generated: str, track_dir, write=True) -> dict:
    """新增/覆蓋本週紀錄 → （可選）寫檔 → 結算並回傳彙總。write=False 時只讀不寫（測試/合成資料用）。"""
    rows = load(track_dir)
    rec = make_record(cur, sox_last, generated)
    # 同一週只留一筆：舊紀錄沒有 week 欄位時由 asof 推得。正式紀錄不會被同週較早的暫定紀錄覆蓋。
    wk = rec["week"]
    old_same = [r for r in rows if (r.get("week") or week_key(r["asof"])) == wk]
    if rec["provisional"] and any(not r.get("provisional") and r["asof"] >= rec["asof"] for r in old_same):
        pass                                   # 本週已有較新的正式紀錄：保留它
    else:
        rows = [r for r in rows if (r.get("week") or week_key(r["asof"])) != wk] + [rec]
    rows.sort(key=lambda r: r["asof"])
    if write:
        save(track_dir, rows)
    return summarize(rows, fwd, wd)
