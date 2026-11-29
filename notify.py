"""Email 通知：只在「狀態改變」或「資料有問題」時寄信，平常安靜。

用法（GitHub Actions 已自動呼叫，本機也能測）：
  python notify.py                 # 讀 docs/results.json，和上次狀態比對，有變化才寄
  python notify.py --dry-run       # 只印出會寄什麼，不寄、不更新狀態
  python notify.py --test          # 寄一封測試信（確認帳號密碼、收件人都設對）
  python notify.py --alert "文字"  # 直接寄一封警示信（Actions 計算失敗時用）

要設定的環境變數（GitHub 上放在 Settings → Secrets and variables → Actions）：
  EMAIL_USER          寄件 Gmail 帳號（例 yourname@gmail.com）
  EMAIL_APP_PASSWORD  Gmail「應用程式密碼」16 碼（不是登入密碼）
  EMAIL_TO            收件人，多個用逗號分隔（可以和寄件相同）
  REPORT_URL          （選填）報表網址，信裡會附連結
  SMTP_HOST / SMTP_PORT（選填）預設 smtp.gmail.com / 465

狀態存在 data/track/notify_state.json（workflow 會一起 commit）。第一次執行只建立基準、不寄信，之後才比對。
寄信失敗時不會更新狀態，下次執行會再試一次，不會漏通知。
"""
from __future__ import annotations
import argparse, json, os, smtplib, ssl, sys
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "docs" / "results.json"
STATE = ROOT / "data" / "track" / "notify_state.json"


# ---------- 判斷要通知什麼 ----------
def snapshot(res: dict) -> dict:
    st, cu, ph = res["strategy"], res["current"], res.get("phase") or {}
    wk = (res["meta"].get("fresh") or {}).get("week") or {}
    near = (st["held"] and st["bull_now"] - st["exit_max"] <= 1) or ((not st["held"]) and st["need_entry"] - st["bull_now"] <= 1)
    return dict(week=cu["date"], held=bool(st["held"]), phase=ph.get("state"), near=bool(near),
                score=cu["score"], bull=st["bull_now"], n=st["n_now"], entry=st["entry"], exit=st["exit"],
                need_entry=st["need_entry"], exit_max=st["exit_max"], since=st.get("since"),
                data_issue=(f"gap:{wk.get('week_end')}" if wk.get("status") == "gap" else
                            "stale" if res["meta"].get("stale") else None),
                data_reason=(wk.get("reason") if wk.get("status") == "gap" else res["meta"].get("error")))


def diff(prev: dict, cur: dict) -> list:
    ev = []
    if cur["held"] != prev.get("held"):
        if cur["held"]:
            ev.append(("進場訊號", f"主策略轉為「持有」：週 {cur['week']} 分數 {cur['score']:.0f} ≥ {cur['entry']}（偏多 {cur['bull']}/{cur['n']} 顆）。"
                                   "回測假設在訊號週收盤後的下一個交易日收盤成交。"))
        else:
            ev.append(("出場訊號", f"主策略轉為「空手」：週 {cur['week']} 分數 {cur['score']:.0f} < {cur['exit']}（偏多 {cur['bull']}/{cur['n']} 顆）。"
                                   "回測假設在訊號週收盤後的下一個交易日收盤成交。"))
    if cur["phase"] and cur["phase"] != prev.get("phase"):
        ev.append(("階段轉換", f"牛熊階段：{prev.get('phase') or '—'} → {cur['phase']}（週 {cur['week']}，2 週確認後）。階段僅供顯示，不參與進出場。"))
    if cur["near"] and not prev.get("near") and cur["held"] == prev.get("held"):
        if cur["held"]:
            ev.append(("接近出場門檻", f"持有中，偏多只剩 {cur['bull']} 顆（≤{cur['exit_max']} 顆就出場，分數 <{cur['exit']}）。這只是預警。"))
        else:
            ev.append(("接近進場門檻", f"空手中，偏多已有 {cur['bull']} 顆（要 {cur['need_entry']} 顆才進場，分數 ≥{cur['entry']}）。這只是預警。"))
    if cur["data_issue"] and cur["data_issue"] != prev.get("data_issue"):
        ev.append(("資料異常", (cur.get("data_reason") or "資料更新有問題") + "　報表已改用最後一個完整週，請檢查資料抓取。"))
    return ev


# ---------- 寄信 ----------
def build_mail(events: list, cur: dict | None, url: str):
    head = events[0][0] if len(events) == 1 else f"{len(events)} 項通知"
    subj = f"[半導體牛熊] {head}" + (f"｜分數 {cur['score']:.0f}（{cur['week']}）" if cur else "")
    lines = [f"■ {t}\n  {m}" for t, m in events]
    if cur:
        lines.append(f"\n目前：{'持有' if cur['held'] else '空手'}｜分數 {cur['score']:.0f}｜偏多 {cur['bull']}/{cur['n']}｜階段 {cur['phase'] or '—'}｜資料週 {cur['week']}")
    if url:
        lines.append(f"\n完整報表：{url}")
    text = "\n".join(lines)
    rows = "".join(f"<tr><td style='padding:8px 12px;font-weight:700;white-space:nowrap;vertical-align:top'>{escape(t)}</td><td style='padding:8px 12px'>{escape(m)}</td></tr>" for t, m in events)
    foot = (f"<p style='color:#555'>目前：<b>{'持有' if cur['held'] else '空手'}</b>｜分數 <b>{cur['score']:.0f}</b>｜偏多 {cur['bull']}/{cur['n']}｜階段 {escape(str(cur['phase'] or '—'))}｜資料週 {cur['week']}</p>" if cur else "")
    link = f"<p><a href='{escape(url)}'>開啟完整報表</a></p>" if url else ""
    html = f"<div style='font-family:-apple-system,Segoe UI,Noto Sans TC,sans-serif;max-width:640px'><h3 style='margin:0 0 8px'>{escape(subj)}</h3><table style='border-collapse:collapse;border:1px solid #ddd'>{rows}</table>{foot}{link}<p style='color:#999;font-size:12px'>半導體牛熊預判模型自動通知｜僅供參考，非投資建議</p></div>"
    return subj, text, html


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
    a = ap.parse_args()
    url = os.environ.get("REPORT_URL", "")

    if a.test:
        s, t, h = build_mail([("測試信", "Email 通知設定成功。之後只有在進出場訊號、階段轉換或資料異常時才會寄信。")], None, url)
        send(s, t, h); print("測試信已寄出"); return
    if a.alert is not None:
        s, t, h = build_mail([("更新失敗", a.alert)], None, url)
        if a.dry_run: print(s, "\n", t); return
        send(s, t, h); print("警示信已寄出"); return

    res = json.loads(Path(a.results).read_text(encoding="utf-8"))
    if res["meta"].get("synthetic"):
        print("合成資料，不通知"); return
    cur = snapshot(res)
    sp = Path(a.state)
    prev = json.loads(sp.read_text(encoding="utf-8")) if sp.exists() else None
    if prev is None:
        print("第一次執行：只建立基準，不寄信。", {k: cur[k] for k in ("week", "held", "phase")})
        if not a.dry_run:
            sp.parent.mkdir(parents=True, exist_ok=True); sp.write_text(json.dumps(cur, ensure_ascii=False, indent=1), encoding="utf-8")
        return
    ev = diff(prev, cur)
    if not ev:
        print("無變化，不寄信。", {k: cur[k] for k in ("week", "held", "phase")})
        if not a.dry_run and cur != prev:
            sp.write_text(json.dumps(cur, ensure_ascii=False, indent=1), encoding="utf-8")     # 靜默更新（例如分數變動但沒跨門檻）
        return
    s, t, h = build_mail(ev, cur, url)
    print(t)
    if a.dry_run:
        return
    send(s, t, h)
    sp.write_text(json.dumps(cur, ensure_ascii=False, indent=1), encoding="utf-8")            # 寄成功才更新；失敗會留到下次再寄
    print("已寄出：", s)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa
        print("通知失敗：", type(e).__name__, e, file=sys.stderr)
        sys.exit(1)
