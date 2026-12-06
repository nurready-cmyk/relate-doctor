"""Full judge scenario through the real UI in jsdom, against a live in-process server.

Requires node + jsdom (present in the dev sandbox); skipped cleanly elsewhere.
"""
import json, os, shutil, subprocess
from pathlib import Path
import pytest
from http.server import ThreadingHTTPServer
import threading
from relate_doctor.web.server import make_handler

ROOT = Path(__file__).resolve().parent.parent
NODE_PATH_CANDIDATES = [*[q for q in os.environ.get("NODE_PATH", "").split(os.pathsep) if q], "/opt/kiro-agent/node_modules", str(ROOT / "node_modules")]


def _jsdom_path():
    for p in NODE_PATH_CANDIDATES:
        if (Path(p) / "jsdom").exists():
            return p
    return None


node = shutil.which("node")
jsdom = _jsdom_path()
pytestmark = pytest.mark.skipif(not (node and jsdom), reason="node + jsdom not available")


@pytest.fixture(scope="module")
def server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler("e2e-token-0123456789abcdef"))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()
    srv.server_close()


@pytest.fixture(scope="module")
def ui(server):
    env = dict(os.environ, RD_UI_URL=server, RD_UI_TOKEN="e2e-token-0123456789abcdef", NODE_PATH=jsdom)
    out = subprocess.run([node, str(ROOT / "tests" / "web_ui_driver.js")],
                         capture_output=True, text=True, env=env, timeout=600)
    assert out.returncode == 0, out.stderr[-2000:]
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_result_screen(ui):
    assert ui["resultVisible"] and ui["numbers"] == ["46", "10", "3"]
    assert "one guarantee quietly went missing" in ui["headline"]
    assert ui["riskVisible"] and "Order.id" in ui["riskSummary"] and "4 queries" in ui["riskSummary"]
    assert ui["todoCount"] == 3


def _no_overlap(nodes, W, H):
    for i, a in enumerate(nodes):
        for b in nodes[i + 1:]:
            assert a["x"] + W <= b["x"] or b["x"] + W <= a["x"] or \
                   a["y"] + H <= b["y"] or b["y"] + H <= a["y"], (a, b)


def test_graph_screen(ui):
    # persistent nav + hash routing; nav is hidden before the first check
    assert ui["navHiddenAtStart"] and ui["navVisible"] and ui["hashAfterNav"].endswith("/graph")
    # risk view: file + declaration + property + 4 dependents + 1 file = 8 nodes;
    # edges: file->decl + decl->prop + 4 prop->query + 4 query->file = 10
    assert ui["graphNodes"] == 8 and ui["graphEdges"] == 10
    # dedupe: four identical USES_KEY edges carry ONE label
    assert ui["usesKeyLabels"] == 1 and ui["edgeLabels"] >= 3
    assert ui["fontSizes"] and min(float(s) for s in ui["fontSizes"]) >= 10
    # desktop layout fits the content width and one screen of height; nodes never overlap
    ld = ui["layoutDesktop"]
    assert ld["mode"] == "horizontal" and ld["width"] <= 1048 and ld["height"] <= 450
    _no_overlap(ld["nodes"], ld["W"], ld["H"])
    # phone layout: vertical, within 375 px, no overlap either
    lp = ui["layoutPhone"]
    assert lp["mode"] == "vertical" and lp["width"] <= 375 + 1
    _no_overlap(lp["nodes"], lp["W"], lp["H"])
    # the svg on screen uses the horizontal viewBox in this window
    vb = [float(x) for x in ui["svgViewBox"].split()]
    assert vb[2] <= 1048 and vb[3] <= 450
    # the panel is open by default with the risk explanation, not empty space
    assert ui["defaultPanelVisible"] and "Order.id" in ui["defaultPanelTitle"]
    # the rejected declaration node shows the command itself (wrapped to two lines),
    # not the words "rejected declaration"
    assert ui["declNodeLabel"].startswith("CREATE CONSTRAINT")  # words never cut in the middle
    # Show the Cypher exposes the exact query the picture is drawn from, with its rows
    assert ui["cypherRows"] == 4 and "MATCH (df:File)" in ui["cypherText"]
    assert ui["presetCount"] == 5 and ui["presetRows"] >= 1


def test_fix_screen(ui):
    assert "CREATE CONSTRAINT ON (o:Order) ASSERT o.id IS UNIQUE" in ui["fixOld"]
    assert "2 nodes" in ui["proveText"] and "ConstraintVerificationFailed" in ui["proveText"]
    assert "hidden risks: 1 → 0" in ui["recheckText"]
    assert ui["patchVisible"]


def test_queries_and_report(ui):
    assert ui["queryCards"] == 59 and ui["rejectedCards"] == 10
    assert ui["reportHref"].endswith("report.html") and ui["planHref"].endswith("plan.md")


def test_no_js_errors(ui):
    assert ui["errors"] == []
