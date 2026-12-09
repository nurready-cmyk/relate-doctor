"""Build the no-install static demo in docs/demo/ from a REAL run on examples/shop_app.

Everything in docs/demo/data.js is recorded from actual engine calls: the check report,
the constraint proof, the re-check on a temporary copy, and the preset graph queries.
Regenerate: python scripts/build_static_demo.py
"""
from __future__ import annotations
import json, shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
import sys
sys.path.insert(0, str(ROOT))

from relate_doctor.batch import run_batch  # noqa: E402
from relate_doctor.hidden_risk import analyze, prove_constraint_effect  # noqa: E402
from relate_doctor.report_html import render_html  # noqa: E402
from relate_doctor.web import server as web  # noqa: E402
from relate_doctor.migration_graph import QUESTIONS  # noqa: E402
from relate_doctor.migrate import build_patch  # noqa: E402
import relate  # noqa: E402

OUT = ROOT / "docs" / "demo"
TMP = ROOT / ".cache" / "static-demo"


def build() -> dict:
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir(parents=True)
    store = str(TMP / "graph.rl")
    report = run_batch([str(ROOT / "examples" / "shop_app")], store=store)
    risk = report["migration_map"]["hidden_risks"][0]
    prove = prove_constraint_effect(risk["label"], risk["property"])

    job = type("J", (), {})()
    job.id, job.report, job.paths, job.graph_file = "staticdemo", report, [ROOT / "examples" / "shop_app"], store
    web.JOBS_DIR = TMP  # keep temp copies inside .cache
    recheck = web._recheck(job)

    db = relate.connect(store)
    presets = {name: {"query": q, "rows": [dict(r) for r in db.execute(q)]} for name, q in QUESTIONS.items()}
    return {"presetsMeta": web.PRESET_QUERIES, "report": report, "prove": prove,
            "recheck": recheck, "presetResults": presets,
            "migrate": build_patch(ROOT / "examples" / "shop_app", report=report),
            # which query uses which key: the live page rebuilds the key graph from this
            "riskInputs": analyze(report["items"])["graph"]}


BANNER = ('<div class="banner"><b>Recorded results of a real run.</b> Buttons that need the engine '
          'replay what the engine actually returned. Run locally to check your own project: '
          '<code>python -m relate_doctor ui</code>. '
          '<a href="live.html">Or ask the real Relate planner live, in your browser →</a></div>')

BANNER_CSS = """
.banner { background: #fff8e6; color: #5c4a00; border: 1px solid #ecd98b; border-radius: 10px;
  padding: 10px 14px; font-size: 14px; margin: 12px 16px 0; }
@media (prefers-color-scheme: dark) { .banner { background: #2a230e; color: #ecd98b; border-color: #6b5b1e; } }
.local-run { font-family: ui-monospace, Menlo, Consolas, monospace; font-size: 14px; }
"""

CSP = ('<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; script-src \'self\'; '
       'style-src \'self\'; img-src \'self\' data:; base-uri \'none\'; form-action \'none\'">')


def demo_index() -> str:
    """The recorded demo page is the live app's start page, transformed — never a hand-made copy."""
    html = (ROOT / "relate_doctor" / "web" / "static" / "index.html").read_text(encoding="utf-8")
    html = html.replace("<title>Relate Doctor — Neo4j → Relate migration readiness</title>",
                        "<title>Relate Doctor — recorded demo</title>\n" + CSP)
    html = html.replace('<link rel="stylesheet" href="/static/styles.css">',
                        '<link rel="stylesheet" href="styles.css">')
    html = html.replace("<body>", "<body>\n" + BANNER, 1)
    html = html.replace("See the recorded demo", "See the recorded demo")
    html = html.replace("Try the demo shop", "See the recorded demo")
    # no server behind a static page: the upload button is replaced by the local run command
    html = html.replace(
        '<label class="secondary big" for="zip-input">Check my project (.zip)</label>\n'
        '      <input id="zip-input" type="file" accept=".zip,application/zip" hidden>',
        '<span class="secondary big">Run locally: <code class="local-run">python -m relate_doctor ui</code></span>')
    assert "zip-input" not in html, "upload control must be removed from the recorded demo"
    html = html.replace('<script src="/static/app.js"></script>',
                        '<script src="data.js"></script>\n<script src="app.js"></script>')
    return html


def main() -> None:
    data = build()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "data.js").write_text("window.RECORDED = " + json.dumps(data, ensure_ascii=False) + ";\n",
                                 encoding="utf-8")
    (OUT / "report.html").write_text(render_html(data["report"]), encoding="utf-8")
    (OUT / "plan.md").write_text(web._plan_md(data["report"]), encoding="utf-8")
    (OUT / "index.html").write_text(demo_index(), encoding="utf-8")
    for f in ("app.js", "styles.css"):
        shutil.copy(ROOT / "relate_doctor" / "web" / "static" / f, OUT / f)
    with open(OUT / "styles.css", "a", encoding="utf-8") as fh:   # banner CSS belongs to a file, not an inline <style>
        fh.write(BANNER_CSS)
    # live page: Relate compiled to WebAssembly (vendored, unmodified) plans queries in the visitor's tab
    for f in ("live.html", "live.css", "live.js", "live-core.js"):
        shutil.copy(ROOT / "scripts" / "live_demo" / f, OUT / f)
    shutil.rmtree(OUT / "wasm", ignore_errors=True)
    shutil.copytree(ROOT / "third_party" / "relate-wasm", OUT / "wasm", ignore=shutil.ignore_patterns("README.md"))
    print(f"static demo written to {OUT} ({(OUT / 'data.js').stat().st_size} bytes of recorded data)")


if __name__ == "__main__":
    main()
