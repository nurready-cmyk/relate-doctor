"""Candidate rewrites. A rewrite is reported only with its own verification status:
PLAN_BUILT means the real planner accepted it - NOT that behaviour is preserved."""
from __future__ import annotations
import re
from typing import Callable

RULES = [
    ("InvalidPropertyExistence", r"exists\((\w+\.\w+)\)", r"\1 IS NOT NULL", "exists(n.p) was removed; use IS NOT NULL"),
    ("ParseError", r"=\s*\{(\w+)\}", r"= $\1", "old {param} syntax; use $param"),
    ("ParseError", r"CREATE CONSTRAINT ON \((\w+):(\w+)\) ASSERT (\w+\.\w+) IS UNIQUE",
     r"CREATE CONSTRAINT FOR (\1:\2) REQUIRE \3 IS UNIQUE", "Neo4j 4 constraint syntax; use FOR ... REQUIRE"),
    ("UnexpectedSyntax", r"size\((\(\w*\)<?-\[[^\]]*\]->?\(\w*\))\)", r"COUNT { \1 }", "size(pattern) is invalid; use COUNT { pattern }"),
    ("UnsupportedCypherVersion", r"^\s*CYPHER\s+\d+\s+", "", "only Cypher 25 exists; drop the CYPHER directive"),
]


def suggest(query: str, kind: str, gate: Callable[[str], str]) -> dict | None:
    """gate(text) -> status string from the EXPLAIN gate. Returns None when no rule verifies."""
    for k, pat, rep, note in RULES:
        if k == kind and re.search(pat, query):
            fixed = re.sub(pat, rep, query, count=1)
            return {"fixed_query": fixed, "note": note,
                    "verification": gate(fixed),            # PLAN_BUILT / REJECTED / REVIEW_REQUIRED
                    "semantic_equivalence": "NOT_CHECKED"}
    return None
