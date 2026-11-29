"""不重跑模型：用 docs/results.json 套最新的 report_template.html，產生 docs/index.html（預覽版面用）。
用法：python render_offline.py [--simple] [--out docs]"""
import argparse, json
from pathlib import Path
import config as C
import report

ap = argparse.ArgumentParser()
ap.add_argument("--simple", action="store_true")
ap.add_argument("--out", default=str(C.OUT))
a = ap.parse_args()
out = Path(a.out)
res = json.loads((out / "results.json").read_text(encoding="utf-8"))
res["meta"].setdefault("version", C.VERSION)
res["meta"]["simple"] = bool(a.simple) or res["meta"].get("simple", False)
report.render(res, out / "index.html")
print("輸出:", out / "index.html", "｜版號", res["meta"]["version"])
