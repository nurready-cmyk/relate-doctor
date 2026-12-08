"""MCP stdio server for AI agents: hand-rolled JSON-RPC 2.0, zero third-party dependencies.

Relate's own MCP surface is hand-rolled for the same reason (docs/api/mcp/description.md:
"the tool surface is small enough that an external MCP SDK would only add dependency weight",
ADR-0232 §4). stdio carries no auth because there is no trust boundary (same document).

Difference from `relate serve --mcp` (official surface): that one lets an agent RUN Cypher
against a store (get_schema / read_cypher / write_cypher). This server never executes user
queries: `check_cypher` plans a query with EXPLAIN and returns readiness plus a
planner-verified fix; `check_project_risks` returns hidden migration risks with their
graph paths. The two surfaces are complementary.

Honesty note: EXPLAIN proves the planner accepted the query. It does NOT prove the query
returns correct results; fixes are planner-verified rewrites with behaviour NOT_CHECKED.
"""
from __future__ import annotations
import json, sys

PROTOCOL_VERSION = "2025-06-18"
SERVER_INFO = {"name": "relate-doctor", "version": "0.1.0"}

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
]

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
    raise KeyError(name)


def handle(frame: dict) -> dict | None:
    """One JSON-RPC frame -> one response frame, or None for notifications."""
    method, fid, params = frame.get("method"), frame.get("id"), frame.get("params") or {}
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": fid, "result": {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": SERVER_INFO,
            "instructions": "Plan-only Cypher checks for Neo4j -> Relate migration. Queries are never executed."}}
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
