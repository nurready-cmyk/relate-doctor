"""Batch pipeline: extract -> dedupe -> EXPLAIN (subprocess) -> graph evidence -> verified fixes -> report."""
from __future__ import annotations
import json, subprocess, sys, collections
from importlib import metadata
from pathlib import Path
from .extract import extract
from .explain_gate import PLAN_BUILT, REJECTED, REVIEW_REQUIRED
from .fixes import suggest
from .graph import build
from .migration_graph import RISK_GRAPH_QUERY, RISK_QUERY, add_project, add_risk_graph, ask, blocker_name, edges
from .diagnose import evidence, doc_evidence, doc_evidence_by_code, doc_evidence_construct
from . import guarantees, hidden_risk, unprotected

ROOT = Path(__file__).resolve().parent.parent
# running from a clone, or installed with pip (then the data sits inside the package and ROOT is read-only ground)
CHECKOUT = (ROOT / "vendor" / "relate-docs").is_dir()
ADR_DIR = (ROOT / "vendor" / "relate-docs" if CHECKOUT else Path(__file__).parent / "knowledge") / "adr"
DEMO_DIR = ROOT / "examples" / "shop_app" if CHECKOUT else Path(__file__).parent / "demo"
CACHE = ROOT / ".cache" if CHECKOUT else Path.home() / ".cache" / "relate-doctor"
LIMITATIONS = [
    "PLAN_BUILT means Relate's planner accepted the statement; it does not prove the query returns the same results as on Neo4j.",
    "Only static query strings are extracted; dynamic queries are reported as DYNAMIC_QUERY and not analysed.",
    "Schema-dependent warnings (unknown labels, missing indexes) are reported separately; they are not errors.",
    "A fix marked PLAN_BUILT only passed the planner; behaviour preservation is not checked.",
    "EXPLAIN is not an absolute sandbox: checks run in a subprocess with timeouts and an in-memory database.",
]


def gate_many(texts: list[str], timeout: int) -> list[dict]:
    if not texts:
        return []
    try:
        p = subprocess.run([sys.executable, "-m", "relate_doctor.worker"], input=json.dumps(texts), text=True, encoding="utf-8",
                           capture_output=True, timeout=timeout, cwd=ROOT)
        if p.returncode != 0:
            raise RuntimeError(p.stderr[-300:])
        return json.loads(p.stdout)
    except (subprocess.TimeoutExpired, RuntimeError, json.JSONDecodeError):
        return [{"status": REVIEW_REQUIRED, "error": None, "notifications": [], "warnings": ["GATE_UNAVAILABLE"], "plan_operators": []} for _ in texts]


# the whole file was not read, as opposed to one query inside a readable file being dynamic
UNREAD = ("UNSUPPORTED_SOURCE", "UNREADABLE_FILE", "OUTSIDE_PROJECT_LINK", "PYTHON_SYNTAX_ERROR", "JS_SYNTAX_ERROR",
          "JS_PARSER_UNAVAILABLE", "INVALID_JSON", "SCAN_LIMIT")


USER_DOCS = ("limitations.md", "reference/")


def _tier(file: str) -> int:
    return 0 if file.startswith(USER_DOCS) else 1   # 0 = user-facing docs, 1 = API spec (broad, noisy)


def _level(ev: list[dict], docs: list[dict]) -> str:
    """How the evidence relates to the ERROR. It never claims to explain the cause."""
    best = [d for d in docs if _tier(d["file"]) == 0]
    if best:
        by = {d["matched_by"] for d in best}
        what = "error" if "kind" in by else "code" if "code" in by else "construct"
        base = "official_section_names_" + what if what != "construct" else "official_section_documents_construct"
        return base + ("+multiple_files" if len({d["file"] for d in best}) > 1 else "")
    if docs:
        return "api_spec_mentions_error"
    if not ev:
        return "none"
    return "adr_title_names_error" if ev[0]["overlap"] >= 2 else "adr_text_mentions_error"


def _doc_view(rows: list[dict]) -> list[dict]:
    seen, out = {}, []
    for r in rows:
        key = (r["file"], r["line"])
        if key not in seen:
            seen[key] = {"file": r["file"], "heading": r["heading"], "line": r["line"], "excerpt": r["excerpt"],
                         "matched_by": r["matched_by"], "cited_adrs": []}
            out.append(seen[key])
        # only user-facing sections carry their cited ADRs; the broad API spec cites unrelated decisions
        if r["adr"] and _tier(r["file"]) == 0:
            later = [c for c in (r["chain"] or []) if c != r["adr"]]
            seen[key]["cited_adrs"].append({"adr": r["adr"], "status": r["adr_status"], "later_decisions": later,
                                            "note": "SUPERSEDES edges may be partial; verify before treating as current"})
    out.sort(key=lambda s: (_tier(s["file"]), 0 if s["file"] == "limitations.md" else 1, s["line"]))
    return out[:5]


def run_batch(paths: list[str], timeout: int = 120, store: str | None = None, progress=None) -> dict:
    """store: path of the Relate graph file used for evidence (rebuilt on every run; default is the
    git-ignored .cache/ so a check never modifies tracked files).
    progress: optional callable(stage) invoked with real pipeline stages
    ("extract", "plan", "graph", "risks", "report") as they complete."""
    note = progress or (lambda stage: None)
    ex = extract(paths)
    note("extract")
    static = [f for f in ex["found"] if f.text is not None]
    dynamic = [f for f in ex["found"] if f.text is None]
    uniq: dict[str, list[dict]] = collections.OrderedDict()
    for f in static:
        uniq.setdefault(f.text, []).append({"file": f.file, "line": f.line})
    keys = list(uniq)
    results = gate_many(keys, timeout)
    note("plan")

    graph = build(ADR_DIR, store or str(CACHE / "relate_doctor.rl"), docs_dir=ADR_DIR.parent)
    note("graph")
    items = []
    for i, (text, res) in enumerate(zip(keys, results)):
        item = {"id": i + 1, "query": text, "locations": uniq[text], "status": res["status"], "warnings": res["warnings"],
                "error": res["error"], "notifications": res["notifications"], "diagnosis": None, "remediation": None}
        if res["status"] == REJECTED:
            kind = res["error"]["kind"]
            ev = evidence(graph, kind)
            docs = [{**r, "matched_by": "kind"} for r in doc_evidence(graph, kind)] + \
                   [{**r, "matched_by": "code"} for r in doc_evidence_by_code(graph, res["error"]["gql_status"])] + \
                   [{**r, "matched_by": "construct"} for r in doc_evidence_construct(graph, kind, text)]
            item["diagnosis"] = {
                "error_kind": kind, "gql_status": res["error"]["gql_status"], "message": res["error"]["message"],
                "evidence_level": _level(ev, docs), "explains_cause": "NOT_ESTABLISHED",
                "official_sections": _doc_view(docs),
                "evidence": [{"adr": e["mentioned_in"], "title_overlap": e["overlap"], "later_decisions": [c for c in e["chain"] if c != e["mentioned_in"]],
                              "note": "SUPERSEDES edges may be partial; verify before treating as current"} for e in ev[:3]],
            }
            item["remediation"] = suggest(text, kind, lambda t: None)    # verified together below
        items.append(item)
    proposed = [it["remediation"] for it in items if it["remediation"]]
    for fx, res in zip(proposed, gate_many([fx["fixed_query"] for fx in proposed], timeout)):
        fx["verification"] = res["status"]
    fixes_proposed, fixes_verified = len(proposed), sum(fx["verification"] == PLAN_BUILT for fx in proposed)
    for f in dynamic:
        items.append({"id": len(items) + 1, "query": None, "locations": [{"file": f.file, "line": f.line}], "status": REVIEW_REQUIRED,
                      "warnings": [(f.reason or "DYNAMIC_QUERY").split(":")[0]], "error": None, "notifications": [], "diagnosis": {"reason": f.reason}, "remediation": None})
    for item in items:
        item["blocker"] = blocker_name(item) if item["status"] == REJECTED else None
    add_project(graph, items)
    risk_analysis = hidden_risk.analyze(items)
    for r in risk_analysis["risks"]:
        try:
            fixed = hidden_risk.suggest_fixed_constraint(r["label"], r["property"])
        except ValueError:
            r["remediation"] = None
            continue
        r["remediation"] = {
            "fixed_constraint": fixed,
            "verification": gate_many([fixed], 30)[0]["status"],
            "semantic_equivalence": "NOT_CHECKED",
            "engine_proof": hidden_risk.prove_constraint_effect(r["label"], r["property"]),
        }
    add_risk_graph(graph, risk_analysis, items)
    guarantees.add_graph(graph, guarantees.build_inputs(items))
    other_risks = guarantees.risks_from_graph(graph)
    for r in other_risks:
        fixed = guarantees.suggest_fix(r)
        r["remediation"] = None if fixed is None else {
            "fixed_constraint": fixed, "verification": gate_many([fixed], 30)[0]["status"], "semantic_equivalence": "NOT_CHECKED"}
    # a declaration reported as a lost guarantee no longer needs the "not analysed" note;
    # one with no visible dependents keeps it
    explained = {r["rejected_declaration"]["qid"] for r in other_risks}
    risk_analysis["review_required"] = [x for x in risk_analysis["review_required"]
                                        if x["qid"] not in explained or not x["reason"].startswith("constraint form")]
    unprotected.add_graph(graph, unprotected.build_inputs(items))
    undeclared = unprotected.keys_from_graph(graph)
    proposals = [unprotected.suggest_constraint(r) for r in undeclared]
    checked = iter(gate_many([p for p in proposals if p], timeout))
    for r, fixed in zip(undeclared, proposals):
        r["suggestion"] = None if fixed is None else {"constraint": fixed, "verification": next(checked)["status"]}
    note("risks")
    migration_map = ask(graph)
    migration_map["graph_edges"] = edges(graph)
    migration_map["hidden_risks"] = risk_analysis["risks"]
    migration_map["hidden_risk_review_required"] = risk_analysis["review_required"]
    migration_map["hidden_risk_query"] = RISK_QUERY
    migration_map["risk_graph_query"] = RISK_GRAPH_QUERY
    migration_map["guarantee_risks"] = other_risks
    migration_map["guarantee_risk_query"] = guarantees.GUARANTEE_QUERY
    migration_map["unprotected_keys"] = undeclared
    migration_map["unprotected_keys_query"] = unprotected.UNPROTECTED_QUERY
    unread = sorted({f.file for f in dynamic if f.reason.startswith(UNREAD)})
    if ex["files"] == 0:
        coverage = {"state": "NO_SUPPORTED_FILES",
                    "note": "No supported source files (.py, .js, .ts, .json, .cypher, .cql) were found. This is NOT a clean result: nothing was checked."}
    elif not items:
        coverage = {"state": "NO_QUERIES_FOUND",
                    "note": "Supported files were scanned but no Cypher query was recognised. This is NOT a clean result: queries in other languages or built dynamically are not seen."}
    elif unread:
        coverage = {"state": "PARTIAL", "unread_files": unread,
                    "note": f"{len(unread)} file(s) could not be read (unsupported language, broken syntax or a link outside the project). "
                            "Queries in them were NOT checked."}
    else:
        coverage = {"state": "COMPLETE", "note": "Supported sources scanned: .py, JavaScript, TypeScript, .json, .cypher, .cql."}
    counts = collections.Counter(i["status"] for i in items)
    warn = collections.Counter(w for i in items for w in i["warnings"])
    note("report")
    return {
        "tool": {"name": "relate-doctor", "relate_version": metadata.version("relate-db")},
        "extraction": {"files_scanned": ex["files"], "static_found": len(static), "unique_static": len(keys),
                       "dynamic_unresolved": len(dynamic), "non_cypher_skipped": ex["skipped_non_cypher"]},
        "coverage": coverage,
        "planning": {k: counts.get(k, 0) for k in (PLAN_BUILT, REJECTED, REVIEW_REQUIRED)},
        "unresolved_dependencies": dict(sorted(warn.items())),
        "fixes": {"proposed": fixes_proposed, "verified_plan_built": fixes_verified},
        "migration_map": migration_map,
        "items": items,
        "limitations": LIMITATIONS,
    }
