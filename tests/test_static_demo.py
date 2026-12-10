"""docs/demo/ must stay a faithful recording: committed data is compared to a fresh real run."""
import json, shutil
from pathlib import Path
import pytest
from relate_doctor.batch import run_batch
from relate_doctor.hidden_risk import analyze, prove_constraint_effect
from relate_doctor.web import server as web
from relate_doctor.migration_graph import QUESTIONS
from relate_doctor.migrate import build_patch
import relate

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "docs" / "demo" / "data.js"


def _recorded():
    text = DATA.read_text(encoding="utf-8")
    assert text.startswith("window.RECORDED = ") and text.rstrip().endswith(";")
    return json.loads(text[len("window.RECORDED = "):].rstrip().rstrip(";"))


@pytest.fixture(scope="module")
def fresh(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sd")
    store = str(tmp / "graph.rl")
    report = run_batch([str(ROOT / "examples" / "shop_app")], store=store)
    risk = report["migration_map"]["hidden_risks"][0]
    job = type("J", (), {})()
    job.id, job.report, job.paths, job.graph_file = "fresh", report, [ROOT / "examples" / "shop_app"], store
    recheck = web._recheck(job)
    db = relate.connect(store)
    presets = {name: {"query": q, "rows": [dict(r) for r in db.execute(q)]} for name, q in QUESTIONS.items()}
    return {"report": report, "prove": prove_constraint_effect(risk["label"], risk["property"]),
            "recheck": recheck, "presetResults": presets,
            "migrate": build_patch(ROOT / "examples" / "shop_app", report=report),
            "riskInputs": analyze(report["items"])["graph"]}


def test_recorded_report_matches_fresh_run(fresh):
    recorded, now = json.loads(json.dumps(_recorded()["report"])), json.loads(json.dumps(fresh["report"]))
    assert recorded["tool"].pop("relate_version") == "1.4.0"   # the recording is made on the pinned engine
    now["tool"].pop("relate_version")                          # a newer engine must give the same report
    assert recorded == now


def test_recorded_proof_matches_fresh_run(fresh):
    assert _recorded()["prove"] == fresh["prove"]


def test_recorded_recheck_matches_fresh_run(fresh):
    assert _recorded()["recheck"] == fresh["recheck"]


def test_recorded_migration_patch_matches_fresh_run(fresh):
    assert _recorded()["migrate"] == fresh["migrate"]


def test_recorded_risk_inputs_match_fresh_run(fresh):
    assert _recorded()["riskInputs"] == fresh["riskInputs"]


def test_recorded_presets_match_fresh_run(fresh):
    assert _recorded()["presetResults"] == fresh["presetResults"]


def test_demo_files_exist_and_banner_present():
    for name in ("index.html", "app.js", "styles.css", "data.js", "report.html", "plan.md"):
        assert (ROOT / "docs" / "demo" / name).exists(), name
    html = (ROOT / "docs" / "demo" / "index.html").read_text(encoding="utf-8")
    assert "Recorded results of a real run" in html
    assert "default-src 'none'" in html


def test_demo_page_has_no_inline_styles_or_scripts_beyond_self():
    """CSP style-src 'self' forbids <style> blocks and style= attributes."""
    html = (ROOT / "docs" / "demo" / "index.html").read_text(encoding="utf-8")
    assert "<style" not in html, "inline <style> violates the page CSP"
    assert 'style="' not in html, "inline style= attributes violate the page CSP"


def test_demo_page_has_no_server_dependent_upload():
    """A static page cannot upload to a server: show the local command instead."""
    html = (ROOT / "docs" / "demo" / "index.html").read_text(encoding="utf-8")
    assert "zip-input" not in html and "Check my project" not in html
    assert "python -m relate_doctor ui" in html
