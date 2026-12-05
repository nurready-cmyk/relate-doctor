"""Link a runtime error kind to ADR evidence by walking the Relate graph."""
from __future__ import annotations
from .adr_parser import parse_dir

# Kinds that depend on the caller's schema/data/files, not on Relate's rules.
ENVIRONMENT_DEPENDENT = {"IndexDoesNotExist", "OperationalError", "ProgrammingError"}

EVIDENCE_Q = """
MATCH (e:ErrorKind {name:$kind})<-[m:MENTIONS]-(a:Adr)
MATCH p = (n:Adr)-[:SUPERSEDES*0..]->(a)
WHERE NOT EXISTS { (:Adr)-[:SUPERSEDES]->(n) }
RETURN a.name AS mentioned_in, m.count AS mentions, m.overlap AS overlap, a.status AS mentioned_status,
       n.name AS governing, n.status AS governing_status, length(p) AS hops,
       [x IN nodes(p) | x.name] AS chain
ORDER BY overlap DESC, mentions DESC, hops DESC, mentioned_in
"""


DOC_EVIDENCE_Q = """
MATCH (e:ErrorKind {name:$kind})<-[nm:NAMES]-(d:DocSection)
OPTIONAL MATCH (d)-[:CITES]->(a:Adr)
OPTIONAL MATCH p = (n:Adr)-[:SUPERSEDES*0..]->(a)
WHERE NOT EXISTS { (:Adr)-[:SUPERSEDES]->(n) }
RETURN d.file AS file, d.heading AS heading, d.line AS line, nm.excerpt AS excerpt,
       a.name AS adr, a.status AS adr_status, n.name AS latest, length(p) AS hops,
       [x IN nodes(p) | x.name] AS chain
ORDER BY file, line, hops DESC
"""


def doc_evidence(db, kind: str) -> list[dict]:
    """Error -> DocSection -> ADR -> later ADRs. Each row keeps file/heading/line/excerpt."""
    return [dict(r) for r in db.execute(DOC_EVIDENCE_Q, {"kind": kind})]


DOC_CONSTRUCT_Q = """
MATCH (e:ErrorKind {name:$kind})<-[nc:NAMES_CONSTRUCT]-(d:DocSection {file:$file})
WHERE nc.literal = $literal
OPTIONAL MATCH (d)-[:CITES]->(a:Adr)
OPTIONAL MATCH p = (n:Adr)-[:SUPERSEDES*0..]->(a)
WHERE NOT EXISTS { (:Adr)-[:SUPERSEDES]->(n) }
RETURN d.file AS file, d.heading AS heading, d.line AS line, nc.excerpt AS excerpt, nc.literal AS literal,
       a.name AS adr, a.status AS adr_status, n.name AS latest, length(p) AS hops,
       [x IN nodes(p) | x.name] AS chain
ORDER BY file, line, hops DESC
"""


def doc_evidence_construct(db, kind: str, query: str) -> list[dict]:
    """Curated links for kinds the docs never name: the official section documents the rejected
    construct itself. Honoured only for queries matching the alias gate (see CONSTRUCT_ALIASES)."""
    import re
    from .docs_parser import CONSTRUCT_ALIASES
    rows = []
    for a in CONSTRUCT_ALIASES:
        if a["kind"] != kind:
            continue
        if a["query"] and not re.search(a["query"], query):
            continue
        rows += [dict(r) for r in db.execute(DOC_CONSTRUCT_Q, {"kind": kind, "file": a["file"], "literal": a["literal"]})]
    return rows


DOC_CODE_Q = """
MATCH (d:DocSection) WHERE $code IN d.codes
OPTIONAL MATCH (d)-[:CITES]->(a:Adr)
OPTIONAL MATCH p = (n:Adr)-[:SUPERSEDES*0..]->(a)
WHERE NOT EXISTS { (:Adr)-[:SUPERSEDES]->(n) }
RETURN d.file AS file, d.heading AS heading, d.line AS line, d.excerpt AS excerpt,
       a.name AS adr, a.status AS adr_status, n.name AS latest, length(p) AS hops,
       [x IN nodes(p) | x.name] AS chain
ORDER BY file, line, hops DESC
"""
# 42N06 is the engine's umbrella syntax-error status shared by many different error kinds,
# so matching a doc section by that code alone would be misleading.
GENERIC_GQL = {"42N06"}


def doc_evidence_by_code(db, code: str | None) -> list[dict]:
    if not code or code in GENERIC_GQL:
        return []
    return [dict(r) for r in db.execute(DOC_CODE_Q, {"code": code})]


def evidence(db, kind: str) -> list[dict]:
    return [dict(r) for r in db.execute(EVIDENCE_Q, {"kind": kind})]


def verdict(db, outcome: dict) -> dict:
    if outcome["status"] == "OK":
        return {"verdict": "PASS", "evidence": []}
    kind = outcome["kind"]
    if kind in ENVIRONMENT_DEPENDENT:
        return {"verdict": "NEEDS REVIEW", "why": "depends on caller's schema/data; not provably a Relate rule", "evidence": []}
    ev = evidence(db, kind)
    if not ev:
        return {"verdict": "FAIL", "why": "runtime-confirmed error; no ADR names this error kind", "confidence": "NONE", "evidence": []}
    if ev:
        top = ev[0]
        conf = "HIGH" if top["overlap"] >= 2 else "LOW"
        return {"verdict": "FAIL", "why": "runtime error with documented decision", "confidence": conf, "evidence": ev}
    return {"verdict": "FAIL", "why": "runtime-confirmed error", "confidence": "NONE", "evidence": []}


# ---- plain-Python baseline for the same question (no graph) ----
def baseline_evidence(adrs: list[dict], kind: str) -> list[dict]:
    by = {a["name"]: a for a in adrs}
    superseded_by: dict[str, list[str]] = {}
    for a in adrs:
        for t in a["supersedes"]:
            superseded_by.setdefault(t, []).append(a["name"])
    out = []
    for a in adrs:
        if kind not in a["kinds"]:
            continue
        stack = [(a["name"], [a["name"]])]
        while stack:
            cur, path = stack.pop()
            newer = [n for n in superseded_by.get(cur, []) if n not in path]
            if not newer:
                out.append({"mentioned_in": a["name"], "governing": cur, "hops": len(path) - 1, "chain": path[::-1]})
            for n in newer:
                stack.append((n, path + [n]))
    return out
