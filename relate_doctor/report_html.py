"""Render one self-contained HTML file: no network, no external libraries, data embedded as JSON."""
from __future__ import annotations
import json
from pathlib import Path

TEMPLATE = Path(__file__).with_name("report_template.html")


def render_html(report: dict) -> str:
    data = json.dumps(report, ensure_ascii=False)
    # user query text goes into a <script> block: neutralise anything that could close it
    data = data.replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    return TEMPLATE.read_text(encoding="utf-8").replace("/*__DATA__*/null", data)
