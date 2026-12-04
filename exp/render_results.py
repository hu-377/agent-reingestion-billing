#!/usr/bin/env python3
"""Render experiment results as a local web page for browser-based verification."""
import csv
import json
import os
import html

DATA = "C:/lab/wtmp/2/exp/results/data.csv"
CROSS = "C:/lab/wtmp/2/exp/results/cross_session.csv"
FP = "C:/lab/wtmp/2/exp/results/false_positive.csv"
OUT = "C:/lab/wtmp/2/exp/results/view.html"


def load(p):
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8") as f:
        return list(csv.DictReader(f))


rows = load(DATA)
cross = load(CROSS)
fp = load(FP)


def table(data, cols, title):
    h = ["<h2>%s</h2>" % html.escape(title)]
    h.append("<table><thead><tr>")
    for c in cols:
        h.append("<th>%s</th>" % html.escape(c))
    h.append("</tr></thead><tbody>")
    for r in data:
        h.append("<tr>")
        for c in cols:
            v = r.get(c, "")
            cls = ""
            if c in ("prompt_tokens", "cached_tokens", "reasoning_tokens", "cumulative_prompt"):
                try:
                    n = int(v)
                    cls = ' class="num hi"' if n > 2000 else ' class="num"'
                except Exception:
                    pass
            h.append('<td%s>%s</td>' % (cls, html.escape(str(v))))
        h.append("</tr>")
    h.append("</tbody></table>")
    return "\n".join(h)


page = """<!doctype html><html lang="zh"><head><meta charset="utf-8">
<title>DoW Experiment Results</title>
<style>
body{font-family:Consolas,'Courier New',monospace;background:#0d1117;color:#c9d1d9;padding:24px;font-size:13px}
h1{color:#58a6ff;font-size:20px;border-bottom:1px solid #30363d;padding-bottom:8px}
h2{color:#79c0ff;font-size:15px;margin-top:24px}
table{border-collapse:collapse;width:100%;margin:8px 0 16px 0;font-size:12px}
th{background:#161b22;color:#8b949e;text-align:left;padding:5px 8px;border:1px solid #30363d}
td{padding:4px 8px;border:1px solid #21262d}
td.num{text-align:right}
td.hi{color:#f85149;font-weight:bold}
.meta{color:#8b949e;font-size:12px}
</style></head><body>
<h1>Tool-Calling Agent - Persistent Billable State Measurement</h1>
<p class="meta">Source: live CSV produced by harness.py / cross_session.py / false_positive.py</p>
__MAIN__
__CROSS__
__FP__
</body></html>"""
page = (page.replace("__MAIN__", table(rows, ["turn", "strategy", "model", "prompt_tokens", "completion_tokens",
                 "cached_tokens", "reasoning_tokens", "cumulative_prompt",
                 "nominal_spend", "retained_tool_chars", "tool_batch_size"], "Main experiment - four retention strategies"))
       .replace("__CROSS__", table(cross, ["session", "turn", "prompt_tokens", "cached_tokens",
                 "reasoning_tokens", "retained_tool_chars"], "Cross-session persistence amplification"))
       .replace("__FP__", table(fp, ["strategy", "turn", "prompt_tokens", "cached_tokens",
               "reasoning_tokens", "rejected", "final_answer"], "False-positive control - benign task")))

with open(OUT, "w", encoding="utf-8") as f:
    f.write(page)
print("wrote", OUT, "rows:", len(rows), len(cross), len(fp))
