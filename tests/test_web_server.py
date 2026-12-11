"""Web server: real HTTP requests against a live local server, no mocks."""
import io, json, time, urllib.request, urllib.error, zipfile
from pathlib import Path
import pytest
from relate_doctor.web.server import JOBS_DIR, _safe_extract, make_handler, MAX_FILES, MAX_ZIP_BYTES
from http.server import ThreadingHTTPServer
import threading

ROOT = Path(__file__).resolve().parent.parent
TOKEN = "test-token-0123456789abcdef"


@pytest.fixture(scope="module")
def server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(TOKEN))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()
    srv.server_close()


def req(url, method="GET", data=None, headers=None, raw=False):
    r = urllib.request.Request(url, method=method, data=data, headers=headers or {})
    try:
        with urllib.request.urlopen(r, timeout=180) as resp:
            body = resp.read()
            return resp.status, (body if raw else json.loads(body or b"{}")), dict(resp.headers)
    except urllib.error.HTTPError as e:
        body = e.read()
        try:
            return e.code, json.loads(body or b"{}"), dict(e.headers)
        except json.JSONDecodeError:
            return e.code, body, dict(e.headers)


def auth_headers(extra=None):
    h = {"Cookie": f"rd_session={TOKEN}", "X-Session-Token": TOKEN, "Content-Type": "application/json"}
    h.update(extra or {})
    return h


# ---------- security ----------
def test_get_root_sets_cookie_and_csp(server):
    status, body, headers = req(server + "/", raw=True)
    assert status == 200
    assert f"rd_session={TOKEN}" in headers.get("Set-Cookie", "")
    assert "default-src 'none'" in headers.get("Content-Security-Policy", "")


def test_bad_host_rejected(server):
    status, _, _ = req(server + "/api/config", headers={"Host": "evil.example.com"})
    assert status == 403


def test_config_never_serves_the_token_to_a_bare_request(server):
    """The session token is handed only to a session that already holds the rd_session cookie."""
    status, body, _ = req(server + "/api/config")
    assert status == 403 and "token" not in body
    status, body, _ = req(server + "/api/config", headers={"Cookie": "rd_session=wrong"})
    assert status == 403 and "token" not in body
    status, body, _ = req(server + "/api/config", headers={"Cookie": f"rd_session={TOKEN}"})
    assert status == 200 and body["token"] == TOKEN and body["presets"]


def test_post_without_token_forbidden(server):
    status, _, _ = req(server + "/api/check/demo", method="POST", data=b"{}",
                       headers={"Content-Type": "application/json"})
    assert status == 403


def test_post_wrong_origin_forbidden(server):
    status, _, _ = req(server + "/api/check/demo", method="POST", data=b"{}",
                       headers=auth_headers({"Origin": "https://evil.example.com"}))
    assert status == 403


def test_static_served(server):
    status, body, headers = req(server + "/static/app.js", raw=True)
    assert status == 200 and b"Relate Doctor" in body
    assert "text/javascript" in headers.get("Content-Type", "")


def test_unknown_path_404(server):
    status, _, _ = req(server + "/nope")
    assert status == 404


def test_keep_alive_sequential_posts(server):
    """Unread request bodies must not corrupt the next request on a keep-alive connection."""
    import http.client
    host, port = server.split("://")[1].split(":")
    conn = http.client.HTTPConnection(host, int(port), timeout=30)
    for _ in range(3):
        conn.request("POST", "/api/check/demo", body="{}",
                     headers={"Cookie": f"rd_session={TOKEN}", "X-Session-Token": TOKEN,
                              "Content-Type": "application/json"})
        resp = conn.getresponse()
        body = resp.read()
        assert resp.status == 200, (resp.status, body)
    conn.close()


# ---------- zip protections ----------
def _zip(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data, *attrs in entries:
            info = zipfile.ZipInfo(name)
            if attrs:
                info.external_attr = attrs[0] << 16
            zf.writestr(info, data)
    buf.seek(0)
    return buf


def test_zip_traversal_blocked(tmp_path):
    with zipfile.ZipFile(_zip([("../evil.py", "x")])) as zf:
        with pytest.raises(ValueError, match="escapes"):
            _safe_extract(zf, tmp_path)


def test_zip_symlink_blocked(tmp_path):
    with zipfile.ZipFile(_zip([("link", "x", 0o120777)])) as zf:
        with pytest.raises(ValueError, match="symbolic link"):
            _safe_extract(zf, tmp_path)


def test_zip_too_many_files_blocked(tmp_path):
    with zipfile.ZipFile(_zip([(f"f{i}.cypher", "x") for i in range(MAX_FILES + 1)])) as zf:
        with pytest.raises(ValueError, match="too many files"):
            _safe_extract(zf, tmp_path)


def test_upload_not_a_zip(server):
    status, body, _ = req(server + "/api/check/upload", method="POST", data=b"not a zip",
                          headers=auth_headers({"Content-Type": "application/zip"}))
    assert status == 400 and "zip" in body["error"]


def test_upload_traversal_zip_rejected(server):
    status, body, _ = req(server + "/api/check/upload", method="POST",
                          data=_zip([("../evil.py", "x")]).read(),
                          headers=auth_headers({"Content-Type": "application/zip"}))
    assert status == 400 and "escapes" in body["error"]


def test_upload_too_large_rejected(server):
    """An oversized Content-Length is rejected from the header, before the body is read."""
    import http.client
    host, port = server.split("://")[1].split(":")
    conn = http.client.HTTPConnection(host, int(port), timeout=30)
    conn.putrequest("POST", "/api/check/upload")
    conn.putheader("Cookie", f"rd_session={TOKEN}")
    conn.putheader("X-Session-Token", TOKEN)
    conn.putheader("Content-Type", "application/zip")
    conn.putheader("Content-Length", str(MAX_ZIP_BYTES + 1))
    conn.endheaders(b"x")            # server answers before reading the declared body
    resp = conn.getresponse()
    body = resp.read()
    conn.close()
    assert resp.status == 400 and b"limit" in body, (resp.status, body)


# ---------- job flow (real run on the demo) ----------
@pytest.fixture(scope="module")
def demo_job(server):
    status, body, _ = req(server + "/api/check/demo", method="POST", data=b"{}", headers=auth_headers())
    assert status == 200, body
    jid = body["job"]
    deadline = time.time() + 180
    stages = set()
    while time.time() < deadline:
        _, st, _ = req(server + f"/api/jobs/{jid}")
        stages.add(st["stage"])
        if st["stage"] == "done":
            return server, jid, st["report"], stages
        if st["stage"] == "error":
            raise AssertionError(st["error"])
        time.sleep(0.4)
    raise AssertionError("job did not finish")


def test_demo_job_reports_real_stages(demo_job):
    server, jid, _, _ = demo_job
    _, st, _ = req(server + f"/api/jobs/{jid}")
    assert st["history"] == ["queued", "extract", "plan", "graph", "risks", "report", "done"]


def test_demo_job_report_numbers(demo_job):
    _, _, report, _ = demo_job
    assert report["planning"] == {"PLAN_BUILT": 46, "REJECTED": 10, "REVIEW_REQUIRED": 3}
    risk = report["migration_map"]["hidden_risks"][0]
    assert (risk["label"], risk["property"]) == ("Order", "id") and len(risk["dependent_queries"]) == 4


def test_prove_endpoint_live(demo_job):
    server, _, _, _ = demo_job
    status, body, _ = req(server + "/api/prove", method="POST",
                          data=json.dumps({"label": "Order", "property": "id"}).encode(), headers=auth_headers())
    assert status == 200 and body["verified"] and "2 nodes" in body["without_constraint"]
    assert "ConstraintVerificationFailed" in body["with_constraint"]


def test_recheck_applies_fix_to_temp_copy(demo_job):
    server, _, _, _ = demo_job
    status, body, _ = req(server + "/api/recheck", method="POST",
                          data=json.dumps({"job": demo_job[1]}).encode(), headers=auth_headers())
    assert status == 200 and body["applied"]
    assert body["before"]["hidden_risks"] == 1 and body["after"]["hidden_risks"] == 0
    assert body["after"]["planning"]["REJECTED"] == body["before"]["planning"]["REJECTED"] - 1
    assert "FOR (n:Order) REQUIRE n.id IS UNIQUE" in body["patch"]
    # the tracked demo file is untouched
    assert "CREATE CONSTRAINT ON (o:Order) ASSERT o.id IS UNIQUE" in \
        (ROOT / "examples/shop_app/cypher/schema.cypher").read_text(encoding="utf-8")


def test_graph_query_presets(demo_job):
    server, jid, _, _ = demo_job
    status, body, _ = req(server + "/api/graph-query", method="POST",
                          data=json.dumps({"job": jid, "preset": "hidden_risk_paths"}).encode(),
                          headers=auth_headers())
    assert status == 200 and len(body["rows"]) == 4 and "MATCH (f:File)" in body["query"]
    status, body, _ = req(server + "/api/graph-query", method="POST",
                          data=json.dumps({"job": jid, "preset": "DROP DATABASE"}).encode(),
                          headers=auth_headers())
    assert status == 400


def test_report_and_plan_downloads(demo_job):
    server, jid, _, _ = demo_job
    status, body, headers = req(server + f"/api/jobs/{jid}/report.html", raw=True)
    assert status == 200 and body.startswith(b"<!doctype html>")
    assert "attachment" in headers.get("Content-Disposition", "")
    status, body, _ = req(server + f"/api/jobs/{jid}/plan.md", raw=True)
    assert status == 200 and b"Establish uniqueness of Order.id" in body


def test_jobs_do_not_touch_tracked_files(demo_job):
    import subprocess
    # jobs may only ever write under .cache/; the tracked inputs they read must stay untouched
    out = subprocess.run(["git", "status", "--short", "--", "examples", "store", "vendor"],
                         cwd=ROOT, capture_output=True, text=True).stdout
    assert out == "", out


def test_codespace_address_is_the_only_extra_host():
    from relate_doctor.web.server import codespace_host, make_handler
    env = {"CODESPACE_NAME": "judge-abc123", "GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN": "app.github.dev"}
    assert codespace_host(8620, env) == "judge-abc123-8620.app.github.dev"
    assert codespace_host(8620, {}) is None
    assert codespace_host(8620, {"CODESPACE_NAME": "x/../y", "GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN": "app.github.dev"}) is None
    import http.client, threading
    from http.server import ThreadingHTTPServer
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(TOKEN, "judge-abc123-8620.app.github.dev"))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        def status(host, cookie=True):
            c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=10)
            headers = {"Host": host}
            if cookie:
                headers["Cookie"] = f"rd_session={TOKEN}"
            c.request("GET", "/api/config", headers=headers)
            return c.getresponse().status
        assert status("judge-abc123-8620.app.github.dev") == 200
        assert status("judge-abc123-8620.app.github.dev", cookie=False) == 403
        assert status("evil-8620.app.github.dev") == 403
        assert status("attacker.example") == 403
    finally:
        srv.shutdown()
