"""The live page runs the vendored Relate WebAssembly engine in the visitor's tab."""
import hashlib, json, re, shutil, subprocess
from pathlib import Path
import pytest
from relate_doctor.hidden_risk import parse_constraint

ROOT = Path(__file__).resolve().parent.parent
DEMO, SRC, VENDOR = ROOT / "docs" / "demo", ROOT / "scripts" / "live_demo", ROOT / "third_party" / "relate-wasm"


def test_live_page_has_no_inline_code_and_a_strict_csp():
    html = (DEMO / "live.html").read_text(encoding="utf-8")
    assert "<style" not in html and 'style="' not in html
    assert not re.search(r"<script(?![^>]*\bsrc=)", html), "inline <script> violates the CSP"
    assert not re.search(r"\son[a-z]+\s*=", html), "inline event handlers violate the CSP"
    csp = re.search(r'Content-Security-Policy" content="([^"]+)"', html).group(1)
    assert "'wasm-unsafe-eval'" in csp and "unsafe-inline" not in csp and "'unsafe-eval'" not in csp
    assert "default-src 'none'" in csp and "connect-src 'self'" in csp


def test_live_page_never_uses_innerhtml():
    for f in ("live.js", "live-core.js"):
        assert "innerHTML" not in (DEMO / f).read_text(encoding="utf-8"), f


def test_demo_copies_match_sources_and_vendored_engine():
    for f in ("live.html", "live.css", "live.js", "live-core.js"):
        assert (DEMO / f).read_bytes() == (SRC / f).read_bytes(), f"{f}: run scripts/build_static_demo.py"
    wasm = (VENDOR / "relate_bg.wasm").read_bytes()
    assert (DEMO / "wasm" / "relate_bg.wasm").read_bytes() == wasm
    assert hashlib.sha256(wasm).hexdigest() in (VENDOR / "NOTICE.md").read_text(encoding="utf-8")
    assert json.loads((VENDOR / "package.json").read_text())["license"] == "Apache-2.0"


def test_index_banner_links_to_the_live_page():
    assert 'href="live.html"' in (DEMO / "index.html").read_text(encoding="utf-8")


@pytest.mark.skipif(not shutil.which("node"), reason="node not available")
def test_wasm_engine_reproduces_the_recorded_run():
    texts = ["CREATE CONSTRAINT ON (o:Order) ASSERT o.id IS UNIQUE",
             "CREATE CONSTRAINT ON (o:Order) ASSERT (o.id) IS UNIQUE",
             "CREATE CONSTRAINT FOR (o:Order) REQUIRE(o.id) IS UNIQUE",
             "create constraint named for (o:`Order`) require o.id is unique",
             "CREATE CONSTRAINT n IF NOT EXISTS FOR (u:User) REQUIRE u.email IS UNIQUE",
             "CREATE CONSTRAINT FOR (o:Order) REQUIRE (o.a, o.b) IS UNIQUE",
             "/* CREATE CONSTRAINT ON (o:Order) ASSERT o.id IS UNIQUE */ RETURN 1",
             "RETURN 'CREATE CONSTRAINT ON (o:Order) ASSERT o.id IS UNIQUE'",
             "CREATE CONSTRAINT `order-id` FOR (o:`Order`) REQUIRE o.`id` IS UNIQUE",
             "CREATE CONSTRAINT $name FOR (o:Order) REQUIRE o.id IS UNIQUE"]
    out = subprocess.run(["node", str(ROOT / "tests" / "live_core_driver.mjs"), json.dumps(texts)],
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    r = json.loads(out.stdout)
    assert r["total"] == 56 and r["same"] == 56 and r["diffs"] == []   # same verdicts as the Python run on 1.4.0
    assert r["parsed"] == [parse_constraint(t) for t in texts]          # same reading as the Python tool
    g = r["graph"]
    rec = json.loads((DEMO / "data.js").read_text(encoding="utf-8")[len("window.RECORDED = "):].rstrip().rstrip(";"))
    assert g["original"]["state"] == "AT_RISK" and g["original"]["status"] == "REJECTED"
    # the graph built in the browser returns exactly the rows the Python run got from its store
    assert g["original"]["rows"] == rec["presetResults"]["risk_graph"]["rows"]
    assert g["fixed"]["state"] == "DECLARED" and g["fixed"]["rows"] == []
    assert g["unused"]["state"] == "NO_USAGE"
    assert g["junk"]["state"] == "NOT_ANALYSED" and g["commented"]["state"] == "NOT_ANALYSED"
    assert r["profile"] == "REVIEW_REQUIRED" and r["empty"] == "REVIEW_REQUIRED"
    assert r["explainPrefixed"] == "PLAN_BUILT" and r["oldSyntax"] == "REJECTED"
