"""MCP stdio server for AI agents: hand-rolled JSON-RPC 2.0, zero third-party dependencies.

Relate's own MCP surface is hand-rolled for the same reason (docs/api/mcp/description.md:
"the tool surface is small enough that an external MCP SDK would only add dependency weight",
ADR-0232 §4). stdio carries no auth because there is no trust boundary (same document).

Difference from `relate serve --mcp` (official surface): that one lets an agent RUN Cypher
against a store (get_schema / read_cypher / write_cypher). This server never executes user
queries: `check_cypher` plans a query with EXPLAIN and returns readiness plus a
planner-verified fix; `check_project_risks` returns hidden migration risks with their
graph paths; `verify_rewrite` lets an AI agent check its own rewrite of a query (the agent
proposes, the Relate planner decides, and a declaration must keep the same guarantee);
`migration_patch` returns a patch of planner-verified rewrites, re-checked on a temporary
copy, without touching the project. The two surfaces are complementary.

Honesty note: EXPLAIN proves the planner accepted the query. It does NOT prove the query
returns correct results; fixes are planner-verified rewrites with behaviour NOT_CHECKED.
"""
from __future__ import annotations
import json, re, sys

PROTOCOL_VERSION = "2025-06-18"
SERVER_INFO = {"name": "relate-doctor", "version": "0.2.0"}

TOOLS = [
    {
        "name": "check_cypher",
        "description": ("Plan one Cypher query against the real Relate planner (EXPLAIN only; the query is "
                        "never executed). Returns PLAN_BUILT / REJECTED / REVIEW_REQUIRED, the engine's error "
                        "fields, and a planner-verified fix when one exists. PLAN_BUILT does not prove the "
                        "query returns correct results."),
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "Cypher statement to check"}},
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "name": "check_project_risks",
        "description": ("Scan a project directory for hidden migration risks: queries that pass planning but "
                        "use a key whose uniqueness constraint declaration was rejected. Returns each risk "
                        "with the graph path (rejected declaration -> property -> dependent queries, with "
                        "files and lines) and a planner-verified fix."),
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "project directory to scan"}},
            "required": ["path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "verify_rewrite",
        "description": ("Check a rewrite of a Cypher statement before using it: the AI proposes, the Relate planner "
                        "decides. Plans the original and the rewrite with EXPLAIN (never executed). For a schema "
                        "declaration it also checks that the rewrite keeps the same guarantee (same kind, label and "
                        "properties), so a rewrite that quietly protects another property is caught. Lists label, "
                        "type and property names, clauses, operators, parameters and literals that the rewrite dropped or added, and flags a rewrite that writes where the original only read. Verdict: REWRITE_ACCEPTED, "
                        "REWRITE_REJECTED, GUARANTEE_CHANGED or NEEDS_REVIEW. Accepted does not prove the same results."),
        "inputSchema": {
            "type": "object",
            "properties": {"original": {"type": "string", "description": "the statement as it is in the project"},
                           "rewritten": {"type": "string", "description": "the proposed replacement"}},
            "required": ["original", "rewritten"],
            "additionalProperties": False,
        },
    },
    {
        "name": "migration_patch",
        "description": ("Build a unified-diff patch of planner-verified rewrites for a project directory and re-check "
                        "it on a temporary copy. Returns the patch, each rewrite with file and line, what must be fixed "
                        "by hand, and rejected / lost-guarantee counts before and after. The project files are never "
                        "modified; apply the patch with `git apply` after review."),
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "project directory"}},
            "required": ["path"],
            "additionalProperties": False,
        },
    },
]

_NAME = re.compile(r"[:.]\s*`?([A-Za-z_]\w*)")                    # :Label, :TYPE, var.property
_MAP_KEY = re.compile(r"[{,]\s*`?([A-Za-z_]\w*)`?\s*:")             # {property: ...}
_STRING = re.compile(r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"")
_KEYWORDS = {"unique", "key", "null"}


def _names(query: str) -> set[str]:
    """Labels, relationship types and property names, by a deliberately simple reading (strings blanked)."""
    q = _STRING.sub("''", query)
    return {n for n in _NAME.findall(q) + _MAP_KEY.findall(q) if n.lower() not in _KEYWORDS}


def _guarantee(query: str) -> dict | None:
    from .hidden_risk import parse_constraint
    from .guarantees import parse_guarantee
    c = parse_constraint(query)
    if c:
        return {"kind": "UNIQUE", "entity": "node", "label": c["label"], "props": [c["property"]]}
    return parse_guarantee(query)


_COMMENT = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)
_EXISTS_FN = re.compile(r"\bexists\s*\(\s*([A-Za-z_]\w*\s*\.\s*`?[A-Za-z_]\w*`?)\s*\)", re.I)
_LOGIC = re.compile(
    r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"|\$\w+|\b\d+(?:\.\d+)?\b|<>|<=|>=|=~|[<>=+*/%-]"
    r"|\b(?:OPTIONAL\s+MATCH|MATCH|WHERE|RETURN|WITH|UNWIND|ORDER\s+BY|SKIP|LIMIT|DISTINCT|UNION|CALL|YIELD"
    r"|CREATE|MERGE|ON\s+CREATE|ON\s+MATCH|SET|REMOVE|DETACH|DELETE|DROP|FOREACH|LOAD\s+CSV"
    r"|AND|OR|XOR|NOT|IN|IS\s+NOT\s+NULL|IS\s+NULL|STARTS\s+WITH|ENDS\s+WITH|CONTAINS|ASC|DESC|DESCENDING|ASCENDING)\b",
    re.I)
_WRITES = {"CREATE", "MERGE", "SET", "REMOVE", "DELETE", "DETACH", "DROP", "FOREACH", "LOAD CSV"}


def _logic(query: str):
    """What a query does, read simply: clauses, operators, parameters and literals, as a multiset.
    exists(x.p) is read as x.p IS NOT NULL, the rewrite Relate needs, so that change alone is not a difference."""
    from collections import Counter
    q = _EXISTS_FN.sub(r"\1 IS NOT NULL", _COMMENT.sub(" ", query))
    tokens = []
    for t in _LOGIC.findall(q):
        t = t if t[:1] in "'\"$" else re.sub(r"\s+", " ", t.upper())
        tokens.append({"ASCENDING": "ASC", "DESCENDING": "DESC"}.get(t, t))
    return Counter(tokens)


def _looks_like_declaration(query: str) -> bool:
    return re.search(r"\bCREATE\s+CONSTRAINT\b", query, re.I) is not None

_NO_FIX = None


def _tool_check_cypher(query: str) -> dict:
    from .batch import gate_many
    from .fixes import suggest
    res = gate_many([query], 60)[0]
    out = {
        "status": res["status"],
        "warnings": res["warnings"],
        "engine_error": res["error"],
        "note": "EXPLAIN only: the query was planned, never executed. PLAN_BUILT does not prove correct results.",
    }
    if res["status"] == "REJECTED" and res["error"]:
        fix = suggest(query, res["error"]["kind"], lambda t: gate_many([t], 30)[0]["status"])
        out["fix"] = fix if fix else _NO_FIX
    return out


def _tool_verify_rewrite(original: str, rewritten: str) -> dict:
    from .batch import gate_many
    before, after = gate_many([original, rewritten], 60)
    out = {
        "original": {"status": before["status"], "engine_error": before["error"]},
        "rewritten": {"status": after["status"], "engine_error": after["error"], "warnings": after["warnings"]},
    }
    dropped, added = sorted(_names(original) - _names(rewritten)), sorted(_names(rewritten) - _names(original))
    out["names"] = {"dropped": dropped, "added": added,
                    "note": "Label, type and property names read by a simple scan; a rename here deserves a look."}
    if after["status"] == "REJECTED":
        verdict = "REWRITE_REJECTED"
    elif _looks_like_declaration(original) or _looks_like_declaration(rewritten):
        g0, g1 = _guarantee(original), _guarantee(rewritten)
        out["guarantee"] = {"original": g0, "rewritten": g1, "same": g0 is not None and g0 == g1}
        if g0 is not None and g0 != g1:
            verdict = "GUARANTEE_CHANGED"          # another guarantee, or none at all (an index, a query)
        elif g0 is None:
            verdict = "NEEDS_REVIEW"               # the original's guarantee could not be read
        else:
            verdict = "REWRITE_ACCEPTED" if after["status"] == "PLAN_BUILT" else "NEEDS_REVIEW"
    else:
        l0, l1 = _logic(original), _logic(rewritten)
        removed, new = sorted((l0 - l1).elements()), sorted((l1 - l0).elements())
        writes = sorted({t for t in new if t in _WRITES} - set(l0))
        out["logic"] = {"removed": removed, "added": new, "new_writes": writes,
                        "note": "Clauses, operators, parameters and literals, read by a simple scan. "
                                "exists(x.p) -> x.p IS NOT NULL counts as no change."}
        if writes:
            verdict = "NEEDS_REVIEW"               # the rewrite writes where the original did not
        elif after["status"] == "PLAN_BUILT" and not dropped and not added and not removed and not new:
            verdict = "REWRITE_ACCEPTED"
        else:
            verdict = "NEEDS_REVIEW"
    out["verdict"] = verdict
    out["note"] = ("EXPLAIN only: neither statement was executed. REWRITE_ACCEPTED means the planner builds a plan and "
                   "either the same guarantee is declared or a simple reading finds the same names, clauses, operators, "
                   "parameters and literals. It does not prove the same results as on Neo4j; anything else is NEEDS_REVIEW.")
    return out


def _tool_migration_patch(path: str) -> dict:
    from .migrate import build_patch
    res = build_patch(path)
    res["how_to_apply"] = "Review the patch, save it as relate.patch in the project folder, then run: git apply relate.patch"
    return res


def _tool_check_project_risks(path: str) -> dict:
    from .batch import run_batch
    rep = run_batch([path])
    m = rep["migration_map"]
    return {
        "path": path,
        "planning": rep["planning"],
        "hidden_risks": m["hidden_risks"],
        "guarantee_risks": m["guarantee_risks"],
        "review_required": m["hidden_risk_review_required"],
        "unprotected_keys": m["unprotected_keys"],   # MERGE keys with no declared constraint: advice, not a blocker
        "graph_query": m["hidden_risk_query"],
        "graph_paths": m["hidden_risk_paths"],
        "note": "Risks are derived from EXPLAIN results and static key usage; REVIEW_REQUIRED covers what could not be established reliably.",
    }


def _call_tool(name: str, args: dict) -> dict:
    if not isinstance(args, dict):
        raise ValueError("arguments must be an object")
    if name == "check_cypher":
        query = args.get("query")
        if not isinstance(query, str) or not query.strip():
            raise ValueError("'query' (non-empty string) is required")
        return _tool_check_cypher(query)
    if name == "check_project_risks":
        path = args.get("path")
        if not isinstance(path, str) or not path.strip():
            raise ValueError("'path' (non-empty string) is required")
        return _tool_check_project_risks(path)
    if name == "verify_rewrite":
        original, rewritten = args.get("original"), args.get("rewritten")
        if not all(isinstance(x, str) and x.strip() for x in (original, rewritten)):
            raise ValueError("'original' and 'rewritten' (non-empty strings) are required")
        return _tool_verify_rewrite(original, rewritten)
    if name == "migration_patch":
        path = args.get("path")
        if not isinstance(path, str) or not path.strip():
            raise ValueError("'path' (non-empty string) is required")
        return _tool_migration_patch(path)
    raise KeyError(name)


def handle(frame: dict) -> dict | None:
    """One JSON-RPC frame -> one response frame, or None for notifications."""
    method, fid, params = frame.get("method"), frame.get("id"), frame.get("params") or {}
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": fid, "result": {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": SERVER_INFO,
            "instructions": ("Plan-only Cypher checks for Neo4j -> Relate migration. Queries are never executed. "
                             "Before you suggest a rewrite of a statement, call verify_rewrite and show its verdict.")}}
    if method in ("notifications/initialized", "notifications/cancelled"):
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": fid, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": fid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        name, args = params.get("name"), params.get("arguments") or {}
        try:
            payload = _call_tool(name, args)
        except KeyError:
            return {"jsonrpc": "2.0", "id": fid, "error": {"code": -32602, "message": f"unknown tool: {name}"}}
        except ValueError as e:
            return {"jsonrpc": "2.0", "id": fid, "error": {"code": -32602, "message": str(e)}}
        except Exception as e:  # tool failure is a protocol-level result, never a crash
            return {"jsonrpc": "2.0", "id": fid, "result": {
                "content": [{"type": "text", "text": f"relate-doctor tool error: {type(e).__name__}: {e}"}],
                "isError": True}}
        return {"jsonrpc": "2.0", "id": fid, "result": {
            "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}]}}
    return {"jsonrpc": "2.0", "id": fid, "error": {"code": -32601, "message": f"method not found: {method}"}}


def serve(stdin=None, stdout=None) -> None:
    """Newline-delimited JSON-RPC loop. Only frames go to stdout; diagnostics to stderr."""
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            frame = json.loads(line)
        except json.JSONDecodeError:
            stdout.write(json.dumps({"jsonrpc": "2.0", "id": None,
                                     "error": {"code": -32700, "message": "parse error"}}) + "\n")
            stdout.flush()
            continue
        response = handle(frame)
        if response is not None:
            stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            stdout.flush()


if __name__ == "__main__":
    serve()
