"""EXPLAIN gate: ask the real Relate planner about a query without executing it.

Uses the engine's own structured output (plan + notifications + error fields) as the
primary diagnostic source. EXPLAIN is NOT an absolute sandbox: callers run it in a
subprocess with a timeout (see worker.py).
"""
from __future__ import annotations
import re
import relate

PLAN_BUILT, REJECTED, REVIEW_REQUIRED = "PLAN_BUILT", "REJECTED", "REVIEW_REQUIRED"

_KIND = re.compile(r"(?:error:\s+(?:parse error:\s+)?|^)([A-Z][A-Za-z0-9]+):")
_LEADING = re.compile(r"^\s*(EXPLAIN|PROFILE)\b", re.I)

# planner notification gql_status -> separate warning flag (never merged into the status)
WARNING_BY_GQL = {
    "01N60": "MISSING_PARAMETERS",
    "01N50": "SCHEMA_DEPENDENCY", "01N51": "SCHEMA_DEPENDENCY", "01N52": "SCHEMA_DEPENDENCY",
    "03C91": "MISSING_INDEX",
    "03N90": "CARTESIAN_PRODUCT",
    "01N01": "DEPRECATED_FEATURE", "01N00": "DEPRECATED_FEATURE",
}


def _ops(node: dict) -> list[str]:
    return [node["operator"]] + [o for c in node.get("children", []) for o in _ops(c)]


def check(query: str) -> dict:
    s = query.strip().rstrip(";")
    m = _LEADING.match(s)
    if m and m.group(1).upper() == "PROFILE":
        return {"status": REVIEW_REQUIRED, "error": None, "notifications": [], "warnings": ["PROFILE_EXECUTES"],
                "plan_operators": []}
    if m:  # already EXPLAIN: strip it so we control the mode
        s = s[m.end():].lstrip()
    db = relate.Database(":memory:")
    try:
        r = db.execute("EXPLAIN " + s)
    except Exception as e:  # engine rejection is the signal we want
        msg = " ".join(str(e).split()).replace("EXPLAIN ", "", 1)
        k = _KIND.search(msg)
        kind = k.group(1) if k else (getattr(e, "kind", None) or type(e).__name__)
        if kind == "SyntaxError" and "parse error" in msg:
            kind = "ParseError"  # generic grammar failure; no more specific engine name
        err = {
            "kind": kind,
            "error_class": getattr(e, "kind", None),
            "gql_status": getattr(e, "gql_status", None),
            "neo4j_code": getattr(e, "neo4j_code", None),
            "stage": getattr(e, "stage", None),
            "message": msg[:400],
        }
        return {"status": REJECTED, "error": err, "notifications": [], "warnings": [], "plan_operators": []}
    notes = [
        {"name": n["code"].split(".")[-1], "gql_status": n.get("gql_status"), "severity": n.get("severity"),
         "category": n.get("category"), "description": n.get("description"), "remedy": n.get("remedy")}
        for n in (r.notifications or [])
    ]
    warnings = sorted({WARNING_BY_GQL[n["gql_status"]] for n in notes if n["gql_status"] in WARNING_BY_GQL})
    ops = _ops(r.plan["root"]) if r.plan else []
    return {"status": PLAN_BUILT, "error": None, "notifications": notes, "warnings": warnings, "plan_operators": ops}
