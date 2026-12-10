"""Fixes from the browser review: zip limits, macOS junk, internal paths, multi-risk, store-drawn graph."""
import io, json, struct, time, urllib.request, urllib.error, zipfile
from pathlib import Path
import pytest
from http.server import ThreadingHTTPServer
import http.client, threading
import relate
from relate_doctor.batch import run_batch
from relate_doctor.extract import extract
from relate_doctor.migration_graph import QUESTIONS, RISK_GRAPH_QUERY
from relate_doctor.web.server import _safe_extract, make_handler, MAX_FILES

ROOT = Path(__file__).resolve().parent.parent
TOKEN = "fix-token-0123456789abcdef"


# ---------- §1.3: the UI graph is drawn from store rows ----------
@pytest.fixture(scope="module")
def shop_store(tmp_path_factory):
    store = str(tmp_path_factory.mktemp("s") / "g.rl")
    run_batch(["examples/shop_app"], store=store)
    return store


def test_risk_graph_query_rows_are_complete(shop_store):
    rows = [dict(r) for r in relate.connect(shop_store).execute(RISK_GRAPH_QUERY)]
    assert len(rows) == 4
    for r in rows:
        assert r["decl_file"].endswith("schema.cypher") and r["decl_qid"]
        assert (r["label"], r["property"]) == ("Order", "id")
        assert r["qid"] and r["text"] and r["file"].endswith("orders.py")
        assert r["how"] in ("CREATE", "MATCH", "MERGE") and r["line"] > 0


def test_graph_rows_disappear_with_the_edge(shop_store, tmp_path):
    """If a USES_KEY edge is removed from the store, it vanishes from the graph data."""
    import shutil
    copy = str(tmp_path / "copy.rl")
    shutil.copy(shop_store, copy)
    db = relate.connect(copy)   # one connection: the store is single-process
    before = next(iter(db.execute("MATCH ()-[u:USES_KEY]->() RETURN count(u) AS c")))["c"]
    db.execute("MATCH (q:Query)-[u:USES_KEY]->(p:Property {label:'Order', name:'id'}) WITH u LIMIT 1 DELETE u")
    rows = list(db.execute(RISK_GRAPH_QUERY))
    after = next(iter(db.execute("MATCH ()-[u:USES_KEY]->() RETURN count(u) AS c")))["c"]
    assert after == before - 1 and len(rows) == 3


# ---------- §1.4: zip limits are enforced early ----------
def _zip_bytes(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in files:
            zf.writestr(name, data)
    return buf.getvalue()


def test_declared_size_rejected_before_writing(tmp_path, monkeypatch):
    """A 51 MB declared file must be rejected from headers alone, before a single write."""
    from relate_doctor.web import server
    monkeypatch.setattr(server, "MAX_TOTAL_UNCOMPRESSED", 1024)
    zf = zipfile.ZipFile(io.BytesIO(_zip_bytes([("big.cypher", "0" * 2048)])))
    with pytest.raises(ValueError, match="declared uncompressed size"):
        _safe_extract(zf, tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_actual_written_bytes_stop_at_limit(tmp_path, monkeypatch):
    """Even when a header lies about the size (declared 10, content 2 MB), writing stops
    at the limit. Uses a minimal duck-typed zip so we test OUR counting loop, not
    CPython's zipfile quirks (a real lying archive ends in BadZipFile before that)."""
    from relate_doctor.web import server
    monkeypatch.setattr(server, "MAX_TOTAL_UNCOMPRESSED", 1_000_000)

    class FakeEntry:
        filename, file_size, external_attr = "big.cypher", 10, 0

    class FakeZip:
        def infolist(self):
            return [FakeEntry()]

        def open(self, info):
            return io.BytesIO(b"A" * 2_000_000)

    with pytest.raises(ValueError, match="uncompressed size above"):
        _safe_extract(FakeZip(), tmp_path)


def test_too_many_files_rejected_from_headers(tmp_path):
    zf = zipfile.ZipFile(io.BytesIO(_zip_bytes([(f"f{i}.cypher", "x") for i in range(MAX_FILES + 1)])))
    with pytest.raises(ValueError, match="too many files"):
        _safe_extract(zf, tmp_path)
    assert list(tmp_path.iterdir()) == []


# ---------- §1.4: Content-Length validation ----------
@pytest.fixture(scope="module")
def server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(TOKEN))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()
    srv.server_close()


def _raw_post(url, body, content_length):
    host, port = url.split("://")[1].split(":")
    conn = http.client.HTTPConnection(host, int(port), timeout=30)
    conn.putrequest("POST", "/api/check/upload")
    conn.putheader("Cookie", f"rd_session={TOKEN}")
    conn.putheader("X-Session-Token", TOKEN)
    if content_length is not None:
        conn.putheader("Content-Length", content_length)
    conn.endheaders(body)
    resp = conn.getresponse()
    out = (resp.status, resp.read())
    conn.close()
    return out


def test_invalid_content_length_rejected(server):
    for bad in ("abc", "-5"):
        status, body = _raw_post(server, b"x", bad)
        assert status == 400 and b"Content-Length" in body, (bad, status, body)


# ---------- §2.1: macOS junk is skipped ----------
def test_macos_junk_skipped(tmp_path):
    (tmp_path / "app.py").write_text('def f(db):\n    db.run("MATCH (n) RETURN n")\n')
    (tmp_path / "._app.py").write_text("garbage not python")
    (tmp_path / ".DS_Store").write_text("junk")
    (tmp_path / "__MACOSX").mkdir()
    (tmp_path / "__MACOSX" / "app.py").write_text("not python (")
    r = extract([str(tmp_path)])
    assert r["files"] == 1 and len(r["found"]) == 1


# ---------- §2.2 + §2.3: uploaded project paths and multi-risk ----------
def _post(url, path, payload):
    r = urllib.request.Request(url + path, method="POST", data=json.dumps(payload).encode(),
                               headers={"Cookie": f"rd_session={TOKEN}", "X-Session-Token": TOKEN,
                                        "Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=300) as resp:
        return json.loads(resp.read())


def _wait_job(url, jid):
    for _ in range(300):
        st = json.loads(urllib.request.urlopen(url + f"/api/jobs/{jid}", timeout=30).read())
        if st["stage"] == "done":
            return st["report"]
        if st["stage"] == "error":
            raise AssertionError(st["error"])
        time.sleep(0.5)
    raise AssertionError("timeout")


def _two_risk_project(tmp_path):
    (tmp_path / "schema.cypher").write_text(
        "CREATE CONSTRAINT ON (o:Order) ASSERT o.id IS UNIQUE;\n"
        "CREATE CONSTRAINT ON (c:Customer) ASSERT c.email IS UNIQUE;\n")
    (tmp_path / "app.py").write_text(
        'def a(tx):\n    tx.run("MERGE (o:Order {id: $id}) RETURN o")\n'
        'def b(tx):\n    tx.run("MERGE (c:Customer {email: $e}) RETURN c")\n')
    return tmp_path


@pytest.fixture(scope="module")
def two_risk(server, tmp_path_factory):
    proj = _two_risk_project(tmp_path_factory.mktemp("p"))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for f in proj.rglob("*"):
            if f.is_file():
                zf.write(f, f.relative_to(proj))
    host, port = server.split("://")[1].split(":")
    conn = http.client.HTTPConnection(host, int(port), timeout=300)
    conn.request("POST", "/api/check/upload", body=buf.getvalue(),
                 headers={"Cookie": f"rd_session={TOKEN}", "X-Session-Token": TOKEN,
                          "Content-Type": "application/zip", "Content-Length": str(len(buf.getvalue()))})
    resp = json.loads(conn.getresponse().read())
    conn.close()
    return server, resp["job"]


def test_upload_paths_are_relative_to_project_root(two_risk):
    server, jid = two_risk
    report = _wait_job(server, jid)
    all_locs = [l["file"] for it in report["items"] for l in it["locations"]]
    assert all_locs and all(not f.startswith("/") and ".cache" not in f for f in all_locs), all_locs
    assert {f.split("/")[0] for f in all_locs} <= {"schema.cypher", "app.py"}


def test_two_risks_found_and_selectable(two_risk):
    server, jid = two_risk
    report = _wait_job(server, jid)
    rs = report["migration_map"]["hidden_risks"]
    assert {(r["label"], r["property"]) for r in rs} == {("Order", "id"), ("Customer", "email")}
    # re-check the second risk only: risks 2 -> 1, rejections drop by exactly one
    out = _post(server, "/api/recheck", {"job": jid, "label": "Customer", "property": "email"})
    assert out["applied"] and out["risk"] == {"label": "Customer", "property": "email"}
    assert out["before"]["hidden_risks"] == 2 and out["after"]["hidden_risks"] == 1
    assert out["after"]["planning"]["REJECTED"] == out["before"]["planning"]["REJECTED"] - 1
    # and the first risk is still there to select
    out2 = _post(server, "/api/recheck", {"job": jid, "label": "Order", "property": "id"})
    assert out2["applied"] and out2["after"]["hidden_risks"] == 1


def test_recheck_unknown_risk_is_honest(two_risk):
    server, jid = two_risk
    _wait_job(server, jid)
    out = _post(server, "/api/recheck", {"job": jid, "label": "Nope", "property": "none"})
    assert out["applied"] is False and "Nope.none" in out["reason"]


def test_action_plan_numbers_every_step_once():
    from relate_doctor.web.server import _plan_md
    risk = lambda p: {"label": "User", "property": p, "rejected_declaration": {"locations": [{"file": "s.cql"}]},
                      "dependent_queries": [{"qid": 1}, {"qid": 1}]}
    report = {"planning": {"PLAN_BUILT": 1, "REJECTED": 2, "REVIEW_REQUIRED": 0}, "migration_map": {
        "hidden_risks": [risk("id"), risk("username")],
        "guarantee_risks": [{"kind": "MANDATORY_PROPERTY", "label": "RATED", "properties": ["rating"],
                             "rejected_declaration": {"file": "s.cql"}, "dependent_queries": []}],
        "top_blockers": [{"blocker": "Neo4j 4.x constraint syntax", "queries": 7, "files": 1}],
        "unprotected_keys": [{"label": "Document", "properties": ["fileName"], "suggestion": None}]}}
    text = _plan_md(report)
    assert [l.split(".")[0] for l in text.splitlines() if l.startswith("## ")] == ["## 1", "## 2", "## 3", "## 4", "## 5"]
    assert "Dependent queries: 1" in text and "Document.fileName" in text
