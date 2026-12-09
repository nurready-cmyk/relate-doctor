"""Undeclared rules: the code gets-or-creates a node by a key (`MERGE (u:User {email: $e})`), so it
assumes there is only one such node, but no constraint for that key is declared anywhere in the project.

(:Query)-[:GETS_OR_CREATES]->(:MergeKey {key, label, props})<-[:DECLARES_KEY]-(:Query)
The Cypher below returns the keys that have the first edge and not the second one.

Why it matters on Relate: at commit time two concurrent writers are only told apart for constrained
values (limitations.md, "Constraints are checked per statement, plus at commit for constrained values").
This is advice, not a migration blocker: it does not change statuses, exit codes or the CI gate.

Only a MERGE of one node with a literal property map is read. MERGE of a whole path, `MERGE (n $map)`
and dynamic queries are ignored, never guessed.
"""
from __future__ import annotations
import re
from .guarantees import NODE_KEY, UNIQUE, parse_guarantee
from .hidden_risk import _IDENT, _LABELS, _PROP_KEY, _clean, _sanitize, _split_labels, parse_constraint, top_level_map

_MERGE_NODE = re.compile(r"\bMERGE\s*(?:[A-Za-z_]\w*\s*=\s*)?\(\s*(?:[A-Za-z_]\w*)?\s*:\s*" + _LABELS + r"\s*\{", re.I)
# a schema declaration this tool cannot take apart: stay silent about the labels it mentions
_OPAQUE_SCHEMA = re.compile(r"\bCREATE\s+CONSTRAINT\b|\bapoc\.schema\.", re.I)
DOC = "limitations.md — Constraints are checked per statement, plus at commit for constrained values"


def _closes_alone(masked: str, brace_end: int) -> bool:
    """True when the map that starts at `brace_end` ends a pattern of one node (no relationship follows)."""
    depth = 0
    for i in range(brace_end, len(masked)):
        c = masked[i]
        if c == "{":
            depth += 1
        elif c == "}":
            if depth == 0:
                rest = masked[i + 1:].lstrip()
                return rest.startswith(")") and not rest[1:].lstrip().startswith(("-", "<"))
            depth -= 1
    return False


def merge_keys(query: str) -> list[dict]:
    """[{labels, props}] for every single-node MERGE with a literal property map."""
    masked = _sanitize(query)
    out = []
    for m in _MERGE_NODE.finditer(masked):
        if not _closes_alone(masked, m.end()):
            continue
        props = sorted({_clean(p.group("prop")) for p in _PROP_KEY.finditer(top_level_map(masked, m.end()))})
        if props:
            out.append({"labels": list(_split_labels(m.group("labels"))), "props": props})
    return out


def _declared(query: str) -> dict | None:
    """(label, props) a statement declares as unique, whether the planner accepts it or not."""
    single = parse_constraint(query)
    if single:
        return {"label": single["label"], "props": {single["property"]}}
    g = parse_guarantee(query)
    if g and g["entity"] == "node" and g["kind"] in (UNIQUE, NODE_KEY):
        return {"label": g["label"], "props": set(g["props"])}
    return None


def build_inputs(items: list[dict]) -> dict:
    keys, uses, declarations, opaque = {}, [], [], []
    for it in items:
        if it["query"] is None:
            continue
        d = _declared(it["query"])
        if d:
            declarations.append({"qid": it["id"], **d})
        elif _OPAQUE_SCHEMA.search(_sanitize(it["query"])) and not parse_guarantee(it["query"]):
            opaque.append(it["query"])
        if it["status"] != "PLAN_BUILT":
            continue
        for k in merge_keys(it["query"]):
            key = ":".join(k["labels"]) + "|" + ",".join(k["props"])
            keys[key] = {"key": key, "label": ":".join(k["labels"]), "labels": k["labels"], "props": k["props"]}
            uses.append({"qid": it["id"], "key": key})
    for key, k in list(keys.items()):
        if any(re.search(r"\b" + re.escape(label) + r"\b", text) for text in opaque for label in k["labels"]):
            del keys[key]
    # a unique subset of the MERGE properties already makes the whole combination unique
    covered = [{"qid": d["qid"], "key": key} for d in declarations for key, k in keys.items()
               if d["label"] in k["labels"] and d["props"] <= set(k["props"])]
    uses = [u for u in uses if u["key"] in keys]
    return {"keys": list(keys.values()), "uses": list({(u["qid"], u["key"]): u for u in uses}.values()), "covered": covered}


UNPROTECTED_QUERY = """MATCH (f:File)-[c:CONTAINS]->(q:Query {status:'PLAN_BUILT'})-[:GETS_OR_CREATES]->(k:MergeKey)
WHERE NOT EXISTS { (k)<-[:DECLARES_KEY]-(:Query) }
RETURN DISTINCT k.key AS key, k.label AS label, k.props AS props, q.qid AS qid, f.path AS file, c.line AS line
ORDER BY key, file, line, qid"""


def add_graph(db, inputs: dict) -> None:
    if not inputs["keys"]:
        return
    db.execute("UNWIND $k AS x CREATE (:MergeKey {key:x.key, label:x.label, props:x.props})", {"k": inputs["keys"]})
    db.execute("UNWIND $u AS x MATCH (q:Query {qid:x.qid}), (k:MergeKey {key:x.key}) CREATE (q)-[:GETS_OR_CREATES]->(k)",
               {"u": inputs["uses"]})
    if inputs["covered"]:
        db.execute("UNWIND $c AS x MATCH (q:Query {qid:x.qid}), (k:MergeKey {key:x.key}) MERGE (q)-[:DECLARES_KEY]->(k)",
                   {"c": inputs["covered"]})


def keys_from_graph(db) -> list[dict]:
    out: dict = {}
    for row in db.execute(UNPROTECTED_QUERY):
        r = out.setdefault(row["key"], {"label": row["label"], "properties": list(row["props"]), "queries": []})
        r["queries"].append({"qid": row["qid"], "file": row["file"], "line": row["line"]})
    return sorted(out.values(), key=lambda r: (-len(r["queries"]), r["label"], r["properties"]))


def suggest_constraint(r: dict) -> str | None:
    """Built only from validated identifiers; a multi-label key has no single right target."""
    if not all(_IDENT.match(x) for x in [r["label"], *r["properties"]]):
        return None
    members = ", ".join(f"n.{p}" for p in r["properties"])
    members = members if len(r["properties"]) == 1 else f"({members})"
    return f"CREATE CONSTRAINT FOR (n:{r['label']}) REQUIRE {members} IS UNIQUE"


def describe(r: dict) -> str:
    props = r["properties"]
    return f"{r['label']}.{props[0]}" if len(props) == 1 else f"{r['label']}.({', '.join(props)})"
