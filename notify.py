"""Email 週報／動作通知：每次執行（週任務、手動 Run workflow、本機）都寄一封信；GitHub 的每日 USD 日任務不會呼叫它（見 update.yml），告訴你這週的狀況與該做什麼動作。

信裡一定有：本週動作（探單進場 50%／補滿 100%／MA30 減倉／加回／出清／續抱不動作）、目前艙位、成交時點、停損價、
主策略分數與偏多顆數、牛熊階段（含與上次通知的轉換）、接近門檻預警、探單與 MA30 條件進度、最近艙位事件、資料健康狀態。
主旨前綴：【資料異常】＞【本週動作】（有要下單的動作）＞【週報】（不動作）。手動執行會在主旨標「手動」。

用法（GitHub Actions 已自動呼叫，本機也能測）：
  python notify.py                 # 讀 docs/results.json，一律寄出本週狀況信
  python notify.py --dry-run       # 只印出信的內容，不寄、不更新狀態
  python notify.py --test          # 寄一封測試信（確認帳號密碼、收件人都設對）
  python notify.py --alert "文字"  # 直接寄一封警示信（Actions 計算失敗時用）

要設定的環境變數（GitHub 上放在 Settings → Secrets and variables → Actions）：
  EMAIL_USER / EMAIL_APP_PASSWORD / EMAIL_TO（多個用逗號）；REPORT_URL（選填，信裡附報表連結）
狀態存在 data/track/notify_state.json（用來比對「和上次通知相比」的變化）；寄成功才更新，失敗下次再寄。
"""
from __future__ import annotations
import argparse, datetime as dt, json, os, re, smtplib, ssl, sys
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from html import escape, unescape
from pathlib import Path
import shadow as SH

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "docs" / "results.json"
STATE = ROOT / "data" / "track" / "notify_state.json"
ACTION_KINDS = ("enter", "add", "trim", "exit")
DOT = "資料異常中：這個動作是以最後完整週計算，請先確認資料更新正常再下單。"


# ---------- 整理這週的資料 ----------
def _plain(h): return unescape(re.sub(r"<[^>]+>", "", h or ""))


def _next_day(week: str) -> str:
    d = dt.date.fromisoformat(week) + dt.timedelta(days=1)
    while d.weekday() >= 5: d += dt.timedelta(days=1)
    return d.isoformat() + "（遇休市順延）"


def snapshot(res: dict) -> dict:
    st, cu, ph = res["strategy"], res["current"], res.get("phase") or {}
    wk = (res["meta"].get("fresh") or {}).get("week") or {}
    x = ((res.get("shadow") or {}).get("checks") or {}).get("exec") or {}
    near = (st["held"] and st["bull_now"] - st["exit_max"] <= 1) or ((not st["held"]) and st["need_entry"] - st["bull_now"] <= 1)
    K = (res.get("shadow") or {}).get("checks") or {}
    bt, pr, m3 = K.get("bottom") or {}, K.get("probe") or {}, K.get("ma30") or {}
    # 探單「接近觸發」：空手、主策略未持有、該探單未啟用，且 3 個進場條件已滿足 2 個
    n_b = sum(bool(bt.get(k)) for k in ("deep_ok", "age_ok", "prem_ok")) if bt else 0
    n_p = sum(bool(pr.get(k)) for k in ("trig_now", "deep_ok", "dd_ok")) if pr else 0
    near_b = bool(bt and not st["held"] and not bt.get("active") and n_b == 2)
    near_p = bool(pr and not st["held"] and not pr.get("active") and n_p == 2)
    near_ma = bool(st["held"] and m3.get("w30") is not None and 0 < m3["w30"] <= 0.03 and not m3.get("reduced"))   # 持有中、週收盤在 MA30 上方不到 3%
    return dict(week=cu["date"], held=bool(st["held"]), phase=ph.get("state"), near=bool(near), near_b=near_b, near_p=near_p, near_ma=near_ma, ma30_dist=m3.get("w30"),
                score=cu["score"], bull=st["bull_now"], n=st["n_now"], entry=st["entry"], exit=st["exit"],
                need_entry=st["need_entry"], exit_max=st["exit_max"], since=st.get("since"),
                exec_exposure=x.get("exposure"), exec_label=x.get("label"),
                data_issue=(f"gap:{wk.get('week_end')}" if wk.get("status") == "gap" else "stale" if res["meta"].get("stale") else None),
                data_reason=(wk.get("reason") if wk.get("status") == "gap" else res["meta"].get("error")),
                week_status=wk.get("status"))


def changes(prev, cur) -> list:
    """和上次通知相比的變化（階段轉換、接近門檻、主策略進出、資料異常）。"""
    if not prev: return ["這是第一封通知，之後會列出和上次相比的變化。"]
    out = []
    if cur["held"] != prev.get("held"):
        out.append(f"主策略轉為「{'持有' if cur['held'] else '空手'}」（分數 {cur['score']:.0f}，進 ≥{cur['entry']}／出 <{cur['exit']}）。")
    if cur["phase"] and cur["phase"] != prev.get("phase"):
        out.append(f"牛熊階段：{prev.get('phase') or '—'} → {cur['phase']}（2 週確認後；階段僅供顯示，不參與進出場）。")
    if cur["near"] and not prev.get("near") and cur["held"] == prev.get("held"):
        out.append((f"接近出場門檻：持有中，偏多只剩 {cur['bull']} 顆（≤{cur['exit_max']} 顆就出場）。" if cur["held"]
                    else f"接近進場門檻：空手中，偏多已有 {cur['bull']} 顆（要 {cur['need_entry']} 顆才進場）。"))
    if cur.get("near_b") and not prev.get("near_b"): out.append("接近觸發：築底探單 3 個進場條件已滿足 2 個，再一個條件成立就會以 50% 探單（詳見報表「探單與 MA30 條件進度」）。")
    if cur.get("near_p") and not prev.get("near_p"): out.append("接近觸發：牛初探單 3 個進場條件已滿足 2 個，再一個條件成立就會以 50% 探單（詳見報表）。")
    if cur.get("near_ma") and not prev.get("near_ma"): out.append(f"接近 MA30 減倉線：持有中，週收盤只高於 MA30 {cur['ma30_dist']*100:.1f}%，跌破就減倉到 {int(round((1-SH.MA30['cut'])*100))}%。")
    if prev.get("exec_exposure") is not None and cur.get("exec_exposure") is not None and abs(cur["exec_exposure"] - prev["exec_exposure"]) > 1e-9:
        out.append(f"執行艙位 {prev['exec_exposure']*100:.0f}% → {cur['exec_exposure']*100:.0f}%。")
    if cur["data_issue"] and cur["data_issue"] != prev.get("data_issue"):
        out.append("資料異常：" + (cur.get("data_reason") or "資料更新有問題") + "　報表已改用最後一個完整週。")
    return out or ["和上次通知相比沒有新的變化。"]


# ---------- 組信 ----------
def build_report(res: dict, cur: dict, prev, url: str, manual: bool):
    x = ((res.get("shadow") or {}).get("checks") or {}).get("exec")
    wkst = cur.get("week_status")
    kind = (x or {}).get("action", {}).get("k")
    act = (x or {}).get("action", {}).get("t") or ("續抱" if cur["held"] else "維持空手")
    tag = "資料異常" if cur["data_issue"] else ("本週動作" if kind in ACTION_KINDS else "週報")
    pos = f"{x['exposure']*100:.0f}%" if x else ("100%" if cur["held"] else "0%")
    subj = f"[半導體牛熊] 【{tag}】{cur['week']}｜{act}｜艙位 {pos}｜分數 {cur['score']:.0f}" + ("（手動）" if manual else "")
    now = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=8)).strftime("%Y-%m-%d %H:%M")
    L, H = [], []                                   # 純文字、HTML
    def sec(title, lines, htmls=None):
        L.append(f"\n■ {title}"); L.extend("  " + l for l in lines)
        H.append(f"<h4 style='margin:16px 0 6px;color:#1d2530'>{escape(title)}</h4>" + "".join(f"<div style='margin:3px 0'>{h}</div>" for h in (htmls or [escape(l) for l in lines])))
    if cur["data_issue"]:
        sec("⚠ 資料異常", [cur.get("data_reason") or "資料更新有問題", "報表已改用最後一個完整週；請檢查資料抓取（Actions 紀錄）。"])
    if x:
        color = {"enter": "#d1453b", "add": "#c8602a", "trim": "#b8860b", "exit": "#2e9e5b"}.get(kind, "#5b6b7f")
        sec("本週動作", [f"{act}", f"目前艙位：{pos}（{x['label']}）；前一週 {x['prev']*100:.0f}%" + (f"；本輪自 {x['since']} 起" if x.get("since") else ""),
                         (DOT if (cur["data_issue"] and kind in ACTION_KINDS) else f"成交時點：{_next_day(cur['week'])} 收盤（回測假設）" if kind in ACTION_KINDS else "不需要下單。")]
            + ([f"停損價（看費半 SOX 週收盤）：{x['stop_px']:,.0f}"] if x.get("stop_px") else []),
            [f"<div style='font-size:20px;font-weight:700;color:{color}'>{escape(act)}</div>", f"目前艙位 <b>{pos}</b>（{escape(x['label'])}）；前一週 {x['prev']*100:.0f}%" + (f"；本輪自 {x['since']} 起" if x.get("since") else ""),
             (escape(DOT) if (cur["data_issue"] and kind in ACTION_KINDS) else f"成交時點：<b>{escape(_next_day(cur['week']))}</b> 收盤（回測假設）" if kind in ACTION_KINDS else "不需要下單。")]
            + ([f"停損價（看費半 SOX 週收盤）：<b>{x['stop_px']:,.0f}</b>"] if x.get("stop_px") else []))
        if x["alerts"]:
            sec("提醒", [_plain(a) for a in x["alerts"]], x["alerts"])
    st_lines = [f"主策略(80/45)：{'持有' if cur['held'] else '空手'}｜分數 {cur['score']:.0f}｜偏多 {cur['bull']}/{cur['n']}（進場需 ≥{cur['need_entry']} 顆、出場於 ≤{cur['exit_max']} 顆）｜階段 {cur['phase'] or '—'}",
                "資料週：" + cur["week"] + {"partial": "（最新一週尚未收完，以最後完整週為準；週五美股收盤後才會有新的動作）", "gap": "（價格缺漏，以最後完整週為準）"}.get(wkst, "")]
    sec("目前狀態", st_lines)
    sec("和上次通知相比", changes(prev, cur))
    cy = (x or {}).get("cycles") or []
    if cy:
        c = cy[-1]; f = lambda v: "—" if v is None else f"{v*100:+.1f}%"
        if c["open"] and c["exp_now"] > 0:
            ln = [f"本輪自 {c['start']} 進場（已 {c['weeks']} 週、最大艙位 {c['peak']*100:.0f}%），含加減倉的累計未實現報酬：費半 {f(c['ret_s'])}、加權 {f(c['ret_t'])}（同期買進持有：費半 {f(c['bh_s'])}、加權 {f(c['bh_t'])}）"]
        else:
            ln = [f"上一輪 {c['start']} → {c['end']} 已結束（{c['weeks']} 週）：完整一輪報酬 費半 {f(c['ret_s'])}、加權 {f(c['ret_t'])}（同期買進持有：費半 {f(c['bh_s'])}、加權 {f(c['bh_t'])}）"]
        done = [k for k in cy if not k["open"]]
        if done: ln.append(f"歷史已結束 {len(done)} 輪，賺錢 {sum(k['ret_s'] > 0 for k in done)} 輪")
        ln.append("（成交價＝訊號週下一交易日收盤；現金不計息、未扣成本；加權為對照，非 00685L 實際價）")
        sec("本輪損益", ln)
    if x:
        sec("探單與 MA30 條件進度", [f"{t['name']}｜{'啟用中' if t['on'] else '未啟用'}｜{_plain(t['detail'])}" for t in x["legs_table"]])
        if x["events"]:
            sec("最近艙位變化", [f"{e['date']}　{e['text']}（{e['frm']*100:.0f}% → {e['to']*100:.0f}%）" for e in x["events"][-5:][::-1]])
    L.append(f"\n執行方式：{'手動執行' if manual else '排程自動'}｜產生時間 {now}（台北）" + (f"\n完整報表：{url}" if url else ""))
    H.append(f"<p style='color:#777;font-size:12px;margin-top:16px'>執行方式：{'手動執行' if manual else '排程自動'}｜產生時間 {now}（台北）</p>" + (f"<p><a href='{escape(url)}'>開啟完整報表</a></p>" if url else ""))
    html = f"<div style='font-family:-apple-system,Segoe UI,Noto Sans TC,sans-serif;max-width:680px;font-size:14px;line-height:1.55'><h3 style='margin:0 0 4px'>{escape(subj)}</h3>{''.join(H)}<p style='color:#999;font-size:12px'>半導體牛熊預判模型自動通知｜混合探單＋MA30 為主要執行策略；參數是看過歷史後挑的，僅供參考，非投資建議</p></div>"
    return subj, "\n".join(L), html


def build_mail(events: list, cur, url: str):
    """簡單通知（測試信、更新失敗警示）。"""
    subj = f"[半導體牛熊] {events[0][0]}"
    text = "\n".join(f"■ {t}\n  {m}" for t, m in events) + (f"\n\n完整報表：{url}" if url else "")
    rows = "".join(f"<tr><td style='padding:8px 12px;font-weight:700;white-space:nowrap;vertical-align:top'>{escape(t)}</td><td style='padding:8px 12px'>{escape(m)}</td></tr>" for t, m in events)
    return subj, text, f"<div style='font-family:-apple-system,Segoe UI,Noto Sans TC,sans-serif;max-width:640px'><h3>{escape(subj)}</h3><table style='border-collapse:collapse;border:1px solid #ddd'>{rows}</table></div>"


def send(subj: str, text: str, html: str):
    user, pw, to = os.environ.get("EMAIL_USER"), os.environ.get("EMAIL_APP_PASSWORD"), os.environ.get("EMAIL_TO")
    miss = [k for k, v in (("EMAIL_USER", user), ("EMAIL_APP_PASSWORD", pw), ("EMAIL_TO", to)) if not v]
    if miss:
        raise RuntimeError("缺少環境變數／Secrets：" + "、".join(miss))
    rcpt = [x.strip() for x in to.replace(";", ",").split(",") if x.strip()]
    msg = MIMEMultipart("alternative")
    msg["Subject"], msg["From"], msg["To"] = subj, user, ", ".join(rcpt)
    msg.attach(MIMEText(text, "plain", "utf-8"))
    msg.attach(MIMEText(html, "html", "utf-8"))
    host, port = os.environ.get("SMTP_HOST", "smtp.gmail.com"), int(os.environ.get("SMTP_PORT", "465"))
    with smtplib.SMTP_SSL(host, port, context=ssl.create_default_context(), timeout=30) as s:
        s.login(user, pw.replace(" ", ""))        # Gmail 應用程式密碼顯示時帶空格，去掉也可
        s.sendmail(user, rcpt, msg.as_string())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default=str(RESULTS))
    ap.add_argument("--state", default=str(STATE))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--alert", default=None)
    ap.add_argument("--only-action", action="store_true", help="週一提醒：本週艙位有變動才寄，不更新通知狀態")
    a = ap.parse_args()
    url = os.environ.get("REPORT_URL", "")
    manual = os.environ.get("GITHUB_EVENT_NAME", "") == "workflow_dispatch" or os.environ.get("NOTIFY_MANUAL") == "1"

    if a.test:
        s, t, h = build_mail([("測試信", "Email 通知設定成功。之後每次執行（週五自動、手動 Run workflow）都會寄一封本週狀況信。")], None, url)
        send(s, t, h); print("測試信已寄出"); return
    if a.alert is not None:
        s, t, h = build_mail([("更新失敗", a.alert)], None, url)
        if a.dry_run: print(s, "\n", t); return
        send(s, t, h); print("警示信已寄出"); return

    res = json.loads(Path(a.results).read_text(encoding="utf-8"))
    if res["meta"].get("synthetic"):
        print("合成資料，不通知"); return
    cur = snapshot(res)
    if a.only_action:
        x = ((res.get("shadow") or {}).get("checks") or {}).get("exec") or {}
        age = (dt.date.today() - dt.date.fromisoformat(cur["week"])).days
        if not x.get("changed") or age > 5:
            print("本週沒有要執行的動作，不寄週一提醒"); return
    sp = Path(a.state)
    prev = json.loads(sp.read_text(encoding="utf-8")) if sp.exists() else None
    s, t, h = build_report(res, cur, prev, url, manual)
    print(s); print(t)
    if a.dry_run:
        return
    send(s, t, h)
    if a.only_action:
        print("週一提醒已寄出"); return
    sp.parent.mkdir(parents=True, exist_ok=True)
    sp.write_text(json.dumps(cur, ensure_ascii=False, indent=1), encoding="utf-8")            # 寄成功才更新；失敗會留到下次再寄
    print("已寄出：", s)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa
        print("通知失敗：", type(e).__name__, e, file=sys.stderr)
        sys.exit(1)
