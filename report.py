"""Phase 6：把 results.json 嵌入單一 HTML（Chart.js 內嵌、米色底 #FCF8F0、卡片式）。"""
import json
import re
from pathlib import Path

HERE = Path(__file__).parent
TEMPLATE = HERE / "report_template.html"
CHARTJS = HERE / "vendor" / "chart.umd.min.js"     # Chart.js 4.4.1（MIT），內嵌進報告，不依賴外部 CDN


def render(results: dict, path):
    html = TEMPLATE.read_text(encoding="utf-8")
    payload = json.dumps(results, ensure_ascii=False).replace("</", "<\\/")
    if CHARTJS.exists():       # 找得到本地檔就內嵌；找不到才退回 CDN（模板內的備援標籤）
        lib = CHARTJS.read_text(encoding="utf-8").replace("</script", "<\\/script")
        html = re.sub(r"<!--__CHARTJS__-->.*?<!--/__CHARTJS__-->", lambda m: "<script>" + lib + "</script>", html, flags=re.S)
    Path(path).write_text(html.replace("/*__DATA__*/null", payload), encoding="utf-8")
