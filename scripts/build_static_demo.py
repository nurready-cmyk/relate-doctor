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
from relate_doctor.hidden_risk import prove_constraint_effect  # noqa: E402
from relate_doctor.report_html import render_html  # noqa: E402
from relate_doctor.web import server as web  # noqa: E402
from relate_doctor.migration_graph import QUESTIONS  # noqa: E402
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
            "recheck": recheck, "presetResults": presets}


def main() -> None:
    data = build()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "data.js").write_text("window.RECORDED = " + json.dumps(data, ensure_ascii=False) + ";\n",
                                 encoding="utf-8")
    (OUT / "report.html").write_text(render_html(data["report"]), encoding="utf-8")
    (OUT / "plan.md").write_text(web._plan_md(data["report"]), encoding="utf-8")
    for f in ("app.js", "styles.css"):
        shutil.copy(ROOT / "relate_doctor" / "web" / "static" / f, OUT / f)
    print(f"static demo written to {OUT} ({(OUT / 'data.js').stat().st_size} bytes of recorded data)")


if __name__ == "__main__":
    main()
