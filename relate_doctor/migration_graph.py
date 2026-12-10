"""Put the user's project into the same Relate graph as the official knowledge, then ask it questions.

(:File)-[:CONTAINS {line}]->(:Query)-[:BLOCKED_BY]->(:Blocker)-[:RAISES]->(:ErrorKind)
(:Blocker)-[:DOCUMENTED_IN]->(:DocSection)-[:CITES]->(:Adr)
"""
from __future__ import annotations
import re

_NAMESPACED = re.compile(r"(?:ProcedureNotFound|UnknownFunction):[^:]*?\b([a-z]+)\.[A-Za-z_.]+")


def blocker_name(item: dict) -> str:
    """Group rejections by root construct. Derived only from the engine's error kind and message."""
    d = item["diagnosis"]
    kind, msg = d["error_kind"], d.get("message", "")
    if kind in ("ProcedureNotFound", "UnknownFunction"):
        m = _NAMESPACED.search(msg)
        return f"Some {m.group(1)}.* procedures/functions not provided" if m else "Unknown procedure or function"
    if kind == "UnexpectedSyntax" and "size()" in msg:
        return "size() applied to a pattern"
    if kind == "ParseError":
        if re.search(r"CREATE\s+CONSTRAINT\s+ON\b", item["query"], re.I):
            return "Neo4j 4.x constraint syntax"
        return "Syntax not accepted by the parser"
    return {
        "InvalidPropertyExistence": "exists(variable.property)",
        "UnsupportedAdministrationCommand": "Database administration command",
        "DatabaseNotFound": "USE of another database",
        "TraversalDepthExceeded": "Path length above the hop limit",
        "UnsupportedCypherVersion": "CYPHER version directive",
    }.get(kind, kind)


def add_project(db, items: list[dict]) -> None:
    files = sorted({loc["file"].split("#")[0] for it in items for loc in it["locations"]})
    db.execute("UNWIND $f AS p CREATE (:File {path:p})", {"f": files})
    queries = [{"qid": it["id"], "text": it["query"] or "<dynamic query>", "status": it["status"],
                "fixed": bool(it["remediation"] and it["remediation"]["verification"] == "PLAN_BUILT")} for it in items]
    db.execute("UNWIND $q AS x CREATE (:Query {qid:x.qid, text:x.text, status:x.status, verified_fix:x.fixed})", {"q": queries})
    contains = [{"p": loc["file"].split("#")[0], "qid": it["id"], "line": loc["line"] or 0} for it in items for loc in it["locations"]]
    db.execute("UNWIND $c AS x MATCH (f:File {path:x.p}), (q:Query {qid:x.qid}) CREATE (f)-[:CONTAINS {line:x.line}]->(q)", {"c": contains})
    blocked = [{"qid": it["id"], "b": blocker_name(it), "k": it["diagnosis"]["error_kind"]} for it in items if it["status"] == "REJECTED"]
    if not blocked:
        return
    db.execute("UNWIND $b AS x MERGE (:Blocker {name:x.b})", {"b": blocked})
    db.execute("UNWIND $b AS x MERGE (:ErrorKind {name:x.k})", {"b": blocked})
    db.execute("UNWIND $b AS x MATCH (q:Query {qid:x.qid}), (b:Blocker {name:x.b}) CREATE (q)-[:BLOCKED_BY]->(b)", {"b": blocked})
    db.execute("UNWIND $b AS x MATCH (b:Blocker {name:x.b}), (e:ErrorKind {name:x.k}) MERGE (b)-[:RAISES]->(e)", {"b": blocked})
    # only user-facing documentation sections (the broad API spec is not used as blocker evidence)
    docs = [{"b": blocker_name(it), "id": f'{s["file"]}#{s["line"]}', "by": s["matched_by"]}
            for it in items if it["status"] == "REJECTED"
            for s in it["diagnosis"]["official_sections"] if s["file"] == "limitations.md" or s["file"].startswith("reference/")]
    if docs:
        db.execute("UNWIND $d AS x MATCH (b:Blocker {name:x.b}), (s:DocSection {id:x.id}) MERGE (b)-[:DOCUMENTED_IN {matched_by:x.by}]->(s)", {"d": docs})


# ---------- hidden migration risk: rejected uniqueness declaration vs passed dependent queries ----------
# (:Query)-[:DECLARES]->(:Constraint {type:'UNIQUENESS'})-[:ON]->(:Property {label, name})
# (:Query)-[:USES_KEY {how, line}]->(:Property)

RISK_QUERY = """MATCH (f:File)-[:CONTAINS]->(s:Query {status:'REJECTED'})-[:DECLARES]->(:Constraint)-[:ON]->(p:Property)
MATCH (q:Query {status:'PLAN_BUILT'})-[u:USES_KEY]->(p)
WHERE NOT EXISTS { (p)<-[:ON]-(:Constraint)<-[:DECLARES]-(:Query {status:'PLAN_BUILT'}) }
RETURN f.path, s.text, p.label, p.name, q.text, u.how"""

# The query the risk GRAPH in the UI is drawn from: every node and edge on screen
# is one of these rows (ids, files, lines, edge kinds included).
RISK_GRAPH_QUERY = """MATCH (df:File)-[:CONTAINS]->(s:Query {status:'REJECTED'})-[:DECLARES]->(:Constraint)-[:ON]->(p:Property)
MATCH (q:Query {status:'PLAN_BUILT'})-[u:USES_KEY]->(p)
MATCH (qf:File)-[c:CONTAINS]->(q)
WHERE NOT EXISTS { (p)<-[:ON]-(:Constraint)<-[:DECLARES]-(:Query {status:'PLAN_BUILT'}) }
RETURN df.path AS decl_file, s.qid AS decl_qid, s.text AS decl_text,
       p.label AS label, p.name AS property,
       q.qid AS qid, q.text AS text, qf.path AS file, c.line AS line, u.how AS how
ORDER BY qid, file, how"""


def add_risk_graph(db, analysis: dict, items: list[dict]) -> None:
    decls = analysis["graph"]["declarations"]
    usages = analysis["graph"]["usages"]
    if not decls and not usages:
        return
    props = sorted({(d["label"], d["property"]) for d in decls} | {(u["label"], u["property"]) for u in usages})
    db.execute("UNWIND $p AS x MERGE (:Property {label:x[0], name:x[1]})", {"p": [list(p) for p in props]})
    if decls:
        db.execute("UNWIND $d AS x MERGE (c:Constraint {type:'UNIQUENESS', label:x.label, name:x.property})",
                   {"d": decls})
        db.execute("""UNWIND $d AS x
MATCH (q:Query {qid:x.qid}), (c:Constraint {type:'UNIQUENESS', label:x.label, name:x.property})
CREATE (q)-[:DECLARES]->(c)""", {"d": decls})
        db.execute("""UNWIND $d AS x
MATCH (c:Constraint {type:'UNIQUENESS', label:x.label, name:x.property}), (p:Property {label:x.label, name:x.property})
MERGE (c)-[:ON]->(p)""", {"d": decls})
    if usages:
        db.execute("""UNWIND $u AS x
MATCH (q:Query {qid:x.qid}), (p:Property {label:x.label, name:x.property})
CREATE (q)-[:USES_KEY {how:x.how, line:x.line}]->(p)""",
                   {"u": [{**u, "line": (u["locations"][0]["line"] or 0)} for u in usages]})


QUESTIONS = {
    # Which root cause blocks the most queries, and how far does it spread?
    "top_blockers": """MATCH (b:Blocker)<-[:BLOCKED_BY]-(q:Query)<-[:CONTAINS]-(f:File)
RETURN b.name AS blocker, count(DISTINCT q) AS queries, count(DISTINCT f) AS files,
       count(DISTINCT CASE WHEN q.verified_fix THEN q ELSE null END) AS with_verified_fix
ORDER BY queries DESC, blocker""",
    # If this blocker is resolved, how many of its files have no other rejected query left?
    "files_unblocked_if_resolved": """MATCH (b:Blocker)<-[:BLOCKED_BY]-(:Query)<-[:CONTAINS]-(f:File)
WITH DISTINCT b, f
OPTIONAL MATCH (f)-[:CONTAINS]->(:Query)-[:BLOCKED_BY]->(other:Blocker) WHERE other <> b
WITH b, f, count(other) AS others
RETURN b.name AS blocker, count(f) AS files_affected,
       sum(CASE WHEN others = 0 THEN 1 ELSE 0 END) AS files_without_other_rejections
ORDER BY files_without_other_rejections DESC, files_affected DESC, blocker""",
    # Decisions CORROBORATED by two independent paths: the official section documenting the blocker
    # cites the ADR, and the ADR itself names the same error. A closed loop in the graph.
    "corroborated_decisions": """MATCH (a:Adr)<-[:CITES]-(:DocSection)<-[:DOCUMENTED_IN]-(b:Blocker)-[:RAISES]->(e:ErrorKind)<-[:MENTIONS]-(a)
MATCH (b)<-[:BLOCKED_BY]-(q:Query)
WITH a, b, q ORDER BY b.name
RETURN a.name AS adr, count(DISTINCT q) AS queries, collect(DISTINCT b.name) AS blockers
ORDER BY queries DESC, adr LIMIT 5""",
    # Which files have neither rejected nor review-required queries?
    "files_ready": """MATCH (f:File)
WHERE NOT EXISTS { (f)-[:CONTAINS]->(:Query)-[:BLOCKED_BY]->(:Blocker) }
  AND NOT EXISTS { (f)-[:CONTAINS]->(:Query {status:'REVIEW_REQUIRED'}) }
RETURN f.path AS file ORDER BY file""",
    # Hidden risk, answered by the graph itself: passed queries that use a key whose
    # uniqueness declaration was rejected and has no accepted twin.
    "hidden_risk_paths": RISK_QUERY,
    # The rows the UI risk graph is drawn from (nothing on screen is assembled elsewhere).
    "risk_graph": RISK_GRAPH_QUERY,
}


# Edges drawn in the HTML report: read from the graph, so the picture is the stored data.
EDGES = {
    "file_blocker": """MATCH (f:File)-[:CONTAINS]->(q:Query)-[:BLOCKED_BY]->(b:Blocker)
RETURN f.path AS source, b.name AS target, count(DISTINCT q) AS weight ORDER BY source, target""",
    "blocker_doc": """MATCH (b:Blocker)-[:DOCUMENTED_IN]->(d:DocSection)
RETURN DISTINCT b.name AS source, d.file + ' § ' + d.heading AS target, 1 AS weight ORDER BY source, target""",
    "doc_adr": """MATCH (a:Adr)<-[:CITES]-(d:DocSection)<-[:DOCUMENTED_IN]-(b:Blocker)-[:RAISES]->(:ErrorKind)<-[:MENTIONS]-(a)
RETURN DISTINCT d.file + ' § ' + d.heading AS source, a.name AS target, 1 AS weight ORDER BY source, target""",
}


def edges(db) -> dict:
    return {name: [dict(r) for r in db.execute(q)] for name, q in EDGES.items()}


def ask(db) -> dict:
    out = {name: [dict(r) for r in db.execute(q)] for name, q in QUESTIONS.items()}
    for row in out["corroborated_decisions"]:
        row["blockers"] = sorted(row["blockers"])  # collect() order is not part of the contract
    return out
