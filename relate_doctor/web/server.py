"""Local web server for Relate Doctor: `python -m relate_doctor ui`.

Binds to 127.0.0.1 only. All state-changing endpoints require a double-submit session
token (cookie + X-Session-Token header). Uploads are zip bytes with strict limits and
path/symlink protection. Nothing user-supplied is imported or executed; queries are
planned with EXPLAIN only. Temporary copies live under the git-ignored .cache/jobs/
and are removed when the server stops.
"""
from __future__ import annotations
import atexit, difflib, io, json, re, secrets, shutil, threading, zipfile, zlib
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ..guarantees import describe
from ..unprotected import describe as describe_key
from ..batch import CACHE, DEMO_DIR as DEMO, ROOT, run_batch
from ..extract import _DEPENDENCY_DIRS, READ_SUFFIXES
from ..hidden_risk import prove_constraint_effect, suggest_fixed_constraint
from ..report_html import render_html
from ..migrate import build_patch

STATIC = Path(__file__).with_name("static")
JOBS_DIR = CACHE / "jobs"

MAX_ZIP_BYTES = 50 * 1024 * 1024
MAX_FILES = 2000                      # source files actually unpacked; images and the like are skipped
MAX_ENTRIES = 50_000
MAX_TOTAL_UNCOMPRESSED = 100 * 1024 * 1024
MAX_JOBS = 8
ALLOWED_HOSTS = re.compile(r"^(127\.0\.0\.1|localhost)(:\d+)?$")

PRESET_QUERIES = {
    "top_blockers": "Which root cause blocks the most queries",
    "files_unblocked_if_resolved": "Files with no other rejection once a blocker is fixed",
    "corroborated_decisions": "ADRs confirmed by two independent paths",
    "files_ready": "Files with no rejected or review-required queries",
    "hidden_risk_paths": "Hidden risk: passed queries using a key whose uniqueness declaration was rejected",
}


def _safe_extract(zf: zipfile.ZipFile, dest: Path) -> int:
    """Extract a zip into dest. Limits are enforced from headers BEFORE writing, and the
    actually-written bytes are counted DURING writing with an immediate stop at the limit.
    Traversal and symlinks are rejected. Returns file count."""
    entries = [i for i in zf.infolist() if not i.filename.endswith("/")]
    if len(entries) > MAX_ENTRIES:
        raise ValueError(f"too many entries (limit {MAX_ENTRIES})")
    root = dest.resolve()
    infos = []
    for info in entries:                      # every entry is validated, only source files are written
        if ((info.external_attr >> 16) & 0o170000) == 0o120000:
            raise ValueError(f"symbolic link not allowed: {info.filename}")
        target = (dest / info.filename).resolve()
        if target == root or not target.is_relative_to(root):
            raise ValueError(f"path escapes the target directory: {info.filename}")
        parts = target.relative_to(root).parts
        if target.suffix.lower() in READ_SUFFIXES and not set(parts[:-1]) & _DEPENDENCY_DIRS:
            infos.append(info)
    if len(infos) > MAX_FILES:
        raise ValueError(f"too many files (limit {MAX_FILES} source files)")
    declared = sum(max(i.file_size, 0) for i in infos)
    if declared > MAX_TOTAL_UNCOMPRESSED:
        raise ValueError(f"declared uncompressed size above the {MAX_TOTAL_UNCOMPRESSED // 1024 // 1024} MB limit")
    written, count = 0, 0
    for info in infos:
        target = (dest / info.filename).resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        count += 1
        with zf.open(info) as src, open(target, "wb") as out:
            while chunk := src.read(1024 * 256):
                written += len(chunk)
                if written > MAX_TOTAL_UNCOMPRESSED:
                    raise ValueError(f"uncompressed size above the {MAX_TOTAL_UNCOMPRESSED // 1024 // 1024} MB limit")
                out.write(chunk)
    return count


class Job:
    def __init__(self, jid: str, label: str, paths: list[str]):
        self.id, self.label, self.paths = jid, label, paths
        self.stage, self.report, self.error = "queued", None, None
        self.history: list[str] = ["queued"]
        self.graph_file = str(JOBS_DIR / jid / "graph.rl")
        self.lock = threading.Lock()
        # absolute checked paths are internal (e.g. an uploaded zip's temp dir); they are
        # stripped from everything the user sees, leaving paths relative to the project root
        self.hidden_prefixes = []
        for p in paths:
            pp = Path(p)
            if pp.is_absolute():
                rp = pp.resolve()
                self.hidden_prefixes.append(rp.as_posix() + "/")
                try:  # extraction may also report the cwd-relative form of the same prefix
                    self.hidden_prefixes.append(rp.relative_to(Path.cwd().resolve()).as_posix() + "/")
                except ValueError:
                    pass
        self.hidden_prefixes.sort(key=len, reverse=True)      # the absolute form first, or a part of it is left behind

    def _strip(self, payload):
        if not self.hidden_prefixes:
            return payload
        raw = json.dumps(payload, ensure_ascii=False)
        for pre in self.hidden_prefixes:
            raw = raw.replace(pre, "")
        return json.loads(raw)

    def run(self):
        try:
            def progress(stage):
                with self.lock:
                    self.stage = stage
                    self.history.append(stage)
            self.report = self._strip(run_batch([str(p) for p in self.paths], store=self.graph_file, progress=progress))
            with self.lock:
                self.stage = "done"
                self.history.append("done")
        except Exception as e:
            with self.lock:
                self.stage, self.error = "error", f"{type(e).__name__}: {e}"


class State:
    def __init__(self):
        self.jobs: dict[str, Job] = {}
        self.lock = threading.Lock()

    def start(self, label: str, paths: list[str], jid: str | None = None) -> Job:
        with self.lock:
            if len(self.jobs) >= MAX_JOBS:  # drop the oldest finished job
                done = [j for j in self.jobs.values() if j.stage in ("done", "error")]
                if done:
                    self._discard(done[0])
                else:
                    raise ValueError("too many jobs running; retry shortly")
            job = Job(jid or secrets.token_hex(6), label, paths)
            (JOBS_DIR / job.id).mkdir(parents=True, exist_ok=True)
            self.jobs[job.id] = job
        threading.Thread(target=job.run, daemon=True).start()
        return job

    def _discard(self, job: Job):
        self.jobs.pop(job.id, None)
        shutil.rmtree(JOBS_DIR / job.id, ignore_errors=True)

    def get(self, jid: str) -> Job | None:
        return self.jobs.get(jid)


STATE = State()


def _cleanup():
    shutil.rmtree(JOBS_DIR, ignore_errors=True)


atexit.register(_cleanup)


def _public_job(job: Job) -> dict:
    with job.lock:
        out = {"id": job.id, "label": job.label, "stage": job.stage, "error": job.error,
               "history": list(job.history)}
        if job.stage == "done":
            out["report"] = job.report
        return out


def codespace_host(port: int, env=None) -> str | None:
    """In a GitHub Codespace the browser reaches the app through a private forwarded address
    (only the codespace owner can open it). Return that one exact host, or None elsewhere."""
    import os
    env = os.environ if env is None else env
    name, domain = env.get("CODESPACE_NAME", ""), env.get("GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN", "")
    ok = re.compile(r"^[A-Za-z0-9-]+$")
    if ok.match(name) and re.match(r"^[A-Za-z0-9.-]+$", domain):
        return f"{name}-{port}.{domain}"
    return None


def make_handler(token: str, extra_host: str | None = None):
    def allowed(host: str) -> bool:
        return bool(ALLOWED_HOSTS.match(host)) or (extra_host is not None and host == extra_host)

    class Handler(BaseHTTPRequestHandler):
        server_version = "RelateDoctor/0.1"
        protocol_version = "HTTP/1.1"

        # ---------- helpers ----------
        def log_message(self, *a):
            pass

        def setup(self):
            super().setup()
            self.connection.settimeout(30)   # a silent or trickling client must not pin a thread forever

        def _send(self, code: int, body: bytes, ctype: str, headers: dict | None = None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
                             "connect-src 'self'; font-src 'self'; base-uri 'none'; form-action 'none'")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, payload: dict):
            self._send(code, json.dumps(payload, ensure_ascii=False).encode(), "application/json; charset=utf-8")

        def _host_ok(self) -> bool:
            return allowed(self.headers.get("Host", ""))

        def _origin_ok(self) -> bool:
            origin = self.headers.get("Origin")
            if not origin:
                return True  # curl / non-browser clients carry no Origin
            m = re.match(r"^https?://([^/]+)$", origin)
            return bool(m and allowed(m.group(1)))

        def _token_ok(self) -> bool:
            cookie = self.headers.get("Cookie", "")
            m = re.search(r"(?:^|;\s*)rd_session=([A-Za-z0-9_-]+)", cookie)
            return bool(m and secrets.compare_digest(m.group(1), token)
                        and secrets.compare_digest(self.headers.get("X-Session-Token", ""), token))

        def _guarded(self) -> bool:
            return self._host_ok() and self._origin_ok() and self._token_ok()

        def _body(self, limit: int) -> bytes:
            length = int(self.headers.get("Content-Length") or 0)
            if length < 0 or length > limit:
                raise ValueError("request too large")
            return self.rfile.read(length)

        def _payload(self) -> dict:
            payload = json.loads(self._body(4096) or b"{}")
            if not isinstance(payload, dict):
                raise ValueError("a JSON object is expected")
            return payload

        # ---------- GET ----------
        def do_GET(self):
            try:
                return self._get()
            except Exception as e:               # always answer; never drop the connection
                try:
                    return self._json(500, {"error": f"internal error: {type(e).__name__}"})
                except Exception:
                    self.close_connection = True

        def _get(self):
            if not self._host_ok():
                return self._json(HTTPStatus.FORBIDDEN, {"error": "bad host"})
            path = self.path.split("?")[0]
            if path == "/":
                html = (STATIC / "index.html").read_bytes()
                return self._send(200, html, "text/html; charset=utf-8",
                                  {"Set-Cookie": f"rd_session={token}; Path=/; SameSite=Strict; HttpOnly"})
            if path in ("/static/app.js", "/static/styles.css"):
                ctype = "text/javascript" if path.endswith(".js") else "text/css"
                return self._send(200, (STATIC / path.split("/")[-1]).read_bytes(), f"{ctype}; charset=utf-8")
            if path == "/api/config":
                # the token is handed only to a session already holding the rd_session cookie from
                # GET / — never to a bare request (another local process, or a visitor of a
                # forwarded port accidentally left public in a codespace)
                cookie = self.headers.get("Cookie", "")
                m = re.search(r"(?:^|;\s*)rd_session=([A-Za-z0-9_-]+)", cookie)
                if not (m and secrets.compare_digest(m.group(1), token)):
                    return self._json(HTTPStatus.FORBIDDEN, {"error": "forbidden"})
                return self._json(200, {"token": token, "demo": "shop_app", "presets": PRESET_QUERIES})
            m = re.match(r"^/api/jobs/([0-9a-f]{12})$", path)
            if m:
                job = STATE.get(m.group(1))
                return self._json(200, _public_job(job)) if job else self._json(404, {"error": "unknown job"})
            m = re.match(r"^/api/jobs/([0-9a-f]{12})/(report\.html|plan\.md)$", path)
            if m:
                job = STATE.get(m.group(1))
                if not job or job.stage != "done":
                    return self._json(404, {"error": "no finished job"})
                if m.group(2) == "report.html":
                    return self._send(200, render_html(job.report).encode(), "text/html; charset=utf-8",
                                      {"Content-Disposition": "attachment; filename=relate-doctor-report.html"})
                return self._send(200, _plan_md(job.report).encode(), "text/markdown; charset=utf-8",
                                  {"Content-Disposition": "attachment; filename=relate-doctor-plan.md"})
            return self._json(404, {"error": "not found"})

        # ---------- POST ----------
        def do_POST(self):
            if not self._guarded():
                headers = None
                try:
                    self._body(64 * 1024)  # drain a small body so keep-alive stays aligned
                except ValueError:
                    # a bigger unauthenticated body: answer, announce and close — it cannot stay aligned
                    self.close_connection = True
                    headers = {"Connection": "close"}
                return self._send(HTTPStatus.FORBIDDEN, b'{"error": "forbidden"}',
                                  "application/json; charset=utf-8", headers)
            path = self.path.split("?")[0]
            try:
                if path == "/api/check/demo":
                    self._body(4096)
                    job = STATE.start("demo shop_app", [DEMO])
                    return self._json(200, {"job": job.id})
                if path == "/api/check/upload":
                    raw_len = self.headers.get("Content-Length")
                    if raw_len is None or not raw_len.isdigit():
                        return self._json(400, {"error": "missing or invalid Content-Length"})
                    if int(raw_len) > MAX_ZIP_BYTES:
                        return self._json(400, {"error": f"zip above the {MAX_ZIP_BYTES // 1024 // 1024} MB limit"})
                    data = self._body(MAX_ZIP_BYTES + 1)
                    jid = secrets.token_hex(6)
                    src = JOBS_DIR / jid / "src"
                    src.mkdir(parents=True)
                    try:
                        with zipfile.ZipFile(io.BytesIO(data)) as zf:
                            _safe_extract(zf, src)
                    except zipfile.BadZipFile:
                        shutil.rmtree(src.parent, ignore_errors=True)
                        raise ValueError("not a zip file")
                    except (OSError, RuntimeError, NotImplementedError, zlib.error):   # damaged, encrypted or clashing entries
                        shutil.rmtree(src.parent, ignore_errors=True)
                        raise ValueError("the zip could not be unpacked (damaged, encrypted or conflicting entries)")
                    except ValueError:
                        shutil.rmtree(src.parent, ignore_errors=True)
                        raise
                    job = STATE.start("uploaded project", [src], jid=jid)
                    return self._json(200, {"job": job.id})
                if path == "/api/prove":
                    payload = self._payload()
                    return self._json(200, prove_constraint_effect(str(payload.get("label", "")),
                                                                   str(payload.get("property", ""))))
                if path == "/api/recheck":
                    payload = self._payload()
                    job = STATE.get(str(payload.get("job", "")))
                    if not job or job.stage != "done":
                        return self._json(404, {"error": "no finished job"})
                    return self._json(200, _recheck(job, label=payload.get("label"),
                                                   property_=payload.get("property")))
                if path == "/api/migrate":
                    job = STATE.get(str(self._payload().get("job", "")))
                    if not job or job.stage != "done":
                        return self._json(404, {"error": "no finished job"})
                    return self._json(200, job._strip(build_patch(job.paths[0], report=job.report)))
                if path == "/api/graph-query":
                    payload = self._payload()
                    job = STATE.get(str(payload.get("job", "")))
                    preset = str(payload.get("preset", ""))
                    if preset not in PRESET_QUERIES:
                        return self._json(400, {"error": "unknown preset"})
                    if not job or job.stage != "done":
                        return self._json(404, {"error": "no finished job"})
                    import relate
                    from ..migration_graph import QUESTIONS
                    db = relate.connect(job.graph_file)
                    rows = job._strip([dict(r) for r in db.execute(QUESTIONS[preset])])
                    return self._json(200, {"preset": preset, "query": QUESTIONS[preset], "rows": rows})
            except ValueError as e:
                return self._json(400, {"error": str(e)})
            except json.JSONDecodeError:
                return self._json(400, {"error": "invalid json"})
            except Exception as e:               # always answer; never drop the connection
                return self._json(500, {"error": f"internal error: {type(e).__name__}"})
            return self._json(404, {"error": "not found"})

    return Handler


def _plan_md(report: dict) -> str:
    p, m = report["planning"], report["migration_map"]
    steps: list[tuple[str, list[str]]] = []                 # (title, lines), numbered once at the end
    for r in m.get("hidden_risks", []):
        body = [f"Rejected declaration: `{r['rejected_declaration']['locations'][0]['file']}`",
                f"Dependent queries: {len({d['qid'] for d in r['dependent_queries']})}"]
        if r.get("remediation"):
            body.append(f"Suggested fix (planner-verified): `{r['remediation']['fixed_constraint']}`")
        steps.append((f"Establish uniqueness of {r['label']}.{r['property']} (hidden risk)", body))
    for r in m.get("guarantee_risks", []):
        body = [f"Rejected declaration: `{r['rejected_declaration']['file']}`",
                f"Dependent queries: {len({d['qid'] for d in r['dependent_queries']})}"]
        if r.get("remediation"):
            body.append(f"Suggested fix: `{r['remediation']['fixed_constraint']}`")
        steps.append((f"Restore {describe(r)} (hidden risk)", body))
    for b in m.get("top_blockers", []):
        queries = "query" if b["queries"] == 1 else "queries"
        files = "file" if b["files"] == 1 else "files"
        steps.append((f"{b['blocker']} — {b['queries']} {queries} in {b['files']} {files}", []))
    for r in m.get("unprotected_keys", []):
        body = [f"The code gets-or-creates by this key, no constraint is declared. Advice, not a blocker."]
        if r.get("suggestion"):
            body.append(f"Consider: `{r['suggestion']['constraint']}`")
        steps.append((f"Consider declaring {describe_key(r)} unique", body))
    out = ["# Relate Doctor — action plan", "",
           f"Plan built: {p['PLAN_BUILT']} · rejected: {p['REJECTED']} · review required: {p['REVIEW_REQUIRED']}", ""]
    for n, (title, body) in enumerate(steps, 1):
        out += [f"## {n}. {title}", ""] + ([*body, ""] if body else [])
    return "\n".join(out)


def _recheck(job: Job, label: str | None = None, property_: str | None = None) -> dict:
    """Apply the verified constraint fix of the selected risk to a TEMPORARY COPY, re-run,
    and diff the outcomes. The user's project files are never modified."""
    risks = job.report["migration_map"].get("hidden_risks", [])
    if not risks:
        return {"applied": False, "reason": "no hidden risk with a fix to apply"}
    risk = next((r for r in risks if (label, property_) in ((r["label"], r["property"]), (None, None))), None)
    if risk is None:
        return {"applied": False, "reason": f"no hidden risk for {label}.{property_}"}
    rem = risk.get("remediation")
    if not rem:
        return {"applied": False, "reason": "no planner-verified fix available"}
    decl_file = risk["rejected_declaration"]["locations"][0]["file"]
    target = Path(decl_file)
    if not target.is_absolute():
        under_job = next((Path(p) / decl_file for p in job.paths if (Path(p) / decl_file).exists()), None)
        target = under_job if under_job is not None else ROOT / decl_file
    src_project = next((Path(p) for p in job.paths
                        if target.resolve().is_relative_to(Path(p).resolve())), None)
    if src_project is None:
        return {"applied": False, "reason": "declaration file is outside the checked paths"}
    tmp = JOBS_DIR / job.id / "recheck-src"
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(src_project, tmp)
    rel = target.resolve().relative_to(src_project.resolve())
    old_text = (tmp / rel).read_text(encoding="utf-8")
    decl_query = next(it["query"] for it in job.report["items"]
                      if it["id"] == risk["rejected_declaration"]["qid"])
    if decl_query not in old_text:
        shutil.rmtree(tmp, ignore_errors=True)
        return {"applied": False, "reason": "declaration text not found in the copied file"}
    new_text = old_text.replace(decl_query, rem["fixed_constraint"], 1)
    (tmp / rel).write_text(new_text, encoding="utf-8")
    after = run_batch([str(tmp)], store=str(JOBS_DIR / job.id / "recheck.rl"))
    before_p, after_p = job.report["planning"], after["planning"]
    patch = "\n".join(difflib.unified_diff(old_text.splitlines(), new_text.splitlines(),
                                           fromfile=rel.as_posix(), tofile=rel.as_posix() + " (fixed)", lineterm=""))
    shutil.rmtree(tmp, ignore_errors=True)
    return {
        "applied": True,
        "risk": {"label": risk["label"], "property": risk["property"]},
        "fixed_constraint": rem["fixed_constraint"],
        "patch": patch,
        "before": {"planning": before_p, "hidden_risks": len(job.report["migration_map"]["hidden_risks"])},
        "after": {"planning": after_p, "hidden_risks": len(after["migration_map"]["hidden_risks"])},
    }


def main(port: int = 8620) -> None:
    token = secrets.token_urlsafe(24)
    forwarded = codespace_host(port)
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(token, forwarded))
    url = f"http://127.0.0.1:{server.server_address[1]}"
    print(f"Relate Doctor UI: {url}")
    if forwarded:
        print(f"Open the app: https://{forwarded}  (then click Try the demo shop)", flush=True)
        print("Keep this port's visibility PRIVATE: on a public port anyone with the link could use the app.", flush=True)
    print("Your code stays on this computer. Queries are planned, never executed.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
