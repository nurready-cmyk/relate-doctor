"""Other schema guarantees that silently disappear: mandatory properties, node keys and composite
uniqueness. Same idea as the uniqueness check in hidden_risk.py (which is unchanged): the declaration
is REJECTED, queries that rely on the same properties still get a plan, and the Relate graph puts the
two together.

(:Query)-[:DECLARES]->(:Guarantee {key, kind, label, props})<-[:RELIES_ON {how}]-(:Query)
An accepted declaration that is as strong or stronger also gets a DECLARES edge, so the Cypher below
excludes it.
"""
from __future__ import annotations
import re
from .hidden_risk import _IDENT, _clean, _sanitize, find_key_usages, parse_constraint, top_level_map

NOT_NULL, NODE_KEY, UNIQUE = "MANDATORY_PROPERTY", "NODE_KEY", "COMPOSITE_UNIQUENESS"

_NAME = r"(?:\s+(?!ON\b|FOR\b|IF\b)(?:\$?[A-Za-z_]\w*|`[^`]*`))?(?:\s+IF\s+NOT\s+EXISTS)?"
_HEAD = (r"\bCREATE\s+CONSTRAINT" + _NAME + r"\s+(?:ON|FOR)\s*"
         r"(?:\(\s*(?P<nv>[A-Za-z_]\w*)\s*:\s*(?P<label>[A-Za-z_`][\w`]*)\s*\)"
         r"|\(\s*\)\s*<?-\s*\[\s*(?P<rv>[A-Za-z_]\w*)\s*:\s*(?P<type>[A-Za-z_`][\w`]*)\s*\]\s*->?\s*\(\s*\))"
         r"\s*(?:ASSERT|REQUIRE)\s+")
_EXISTS_OLD = re.compile(_HEAD + r"exists\s*\(\s*(?P<v>[A-Za-z_]\w*)\s*\.\s*(?P<prop>[A-Za-z_`][\w`]*)\s*\)", re.I)
_NOT_NULL = re.compile(_HEAD + r"(?P<v>[A-Za-z_]\w*)\s*\.\s*(?P<prop>[A-Za-z_`][\w`]*)\s+IS\s+NOT\s+NULL\b", re.I)
_KEYED = re.compile(_HEAD + r"(?P<list>\([^()]*\)|[A-Za-z_]\w*\s*\.\s*[A-Za-z_`][\w`]*)\s+IS\s+(?P<what>NODE\s+KEY|UNIQUE)\b", re.I)
_MEMBER = re.compile(r"^\s*(?P<v>[A-Za-z_]\w*)\s*\.\s*(?P<prop>[A-Za-z_`][\w`]*)\s*$")
_REL = re.compile(r"-\s*\[\s*(?P<var>[A-Za-z_]\w*)?\s*:\s*(?P<types>[A-Za-z_`][\w`]*(?:\s*\|\s*:?\s*[A-Za-z_`][\w`]*)*)"
                  r"\s*(?:\*[\d.\s]*)?(?P<brace>\{)?")
_PROP_KEY = re.compile(r"(?P<prop>[A-Za-z_`][\w`]*)\s*:")


def parse_guarantee(query: str) -> dict | None:
    """{kind, entity, label, props} for the forms handled here; None otherwise (single-property
    uniqueness belongs to hidden_risk.parse_constraint)."""
    q = _sanitize(query)
    for pattern in (_EXISTS_OLD, _NOT_NULL, _KEYED):
        m = pattern.search(q)
        if not m:
            continue
        entity = "node" if m.group("label") else "relationship"
        label, var = _clean(m.group("label") or m.group("type")), m.group("nv") or m.group("rv")
        if pattern is _KEYED:
            members = [_MEMBER.match(x) for x in m.group("list").strip("() ").split(",")]
            if entity != "node" or not all(x and x.group("v") == var for x in members):
                return None
            props = [_clean(x.group("prop")) for x in members]
            kind = NODE_KEY if m.group("what").upper().startswith("NODE") else UNIQUE
            if kind == UNIQUE and len(props) == 1:
                return None
        else:
            if m.group("v") != var:
                return None
            props, kind = [_clean(m.group("prop"))], NOT_NULL
        if not label or not all(props):
            return None
        return {"kind": kind, "entity": entity, "label": label, "props": sorted(props)}
    return None


def relationship_usages(query: str) -> list[dict]:
    """(relationship type, property, how). A variable bound to several types is never guessed."""
    q = _sanitize(query)
    out, bound = [], {}
    for m in _REL.finditer(q):
        types = [_clean(t.strip(" :")) for t in m.group("types").split("|")]
        if m.group("var"):
            bound.setdefault(m.group("var"), set()).update(types)
        if len(types) == 1:
            for pk in _PROP_KEY.finditer(top_level_map(q, m.end()) if m.group("brace") else ""):
                out.append({"label": types[0], "property": _clean(pk.group("prop")), "how": "PATTERN"})
    for var, types in bound.items():
        if len(types) != 1:
            continue
        for m in re.finditer(r"(?<![\w.$])" + re.escape(var) + r"\s*\.\s*([A-Za-z_][\w]*)", q):
            out.append({"label": next(iter(types)), "property": m.group(1), "how": "PROPERTY"})
    return list({(u["label"], u["property"], u["how"]): u for u in out}.values())


def _key(g: dict) -> str:
    return "|".join([g["kind"], g["entity"], g["label"], ",".join(g["props"])])


def _covers(accepted: dict, wanted: dict) -> bool:
    if (accepted["entity"], accepted["label"]) != (wanted["entity"], wanted["label"]):
        return False
    a, w = set(accepted["props"]), set(wanted["props"])
    if wanted["kind"] == NOT_NULL:
        return accepted["kind"] in (NOT_NULL, NODE_KEY) and w <= a
    if wanted["kind"] == UNIQUE:                       # a unique subset makes the whole combination unique
        return accepted["kind"] in (UNIQUE, NODE_KEY, "SINGLE_UNIQUE") and a <= w
    return accepted["kind"] == NODE_KEY and a == w


def build_inputs(items: list[dict]) -> dict:
    declared, accepted, relies = [], [], []
    for it in items:
        if it["query"] is None:
            continue
        g = parse_guarantee(it["query"])
        if g:
            declared.append({"qid": it["id"], "key": _key(g), **g})
        if it["status"] == "PLAN_BUILT":
            single = parse_constraint(it["query"])
            if g:
                accepted.append({"qid": it["id"], **g})
            elif single:
                accepted.append({"qid": it["id"], "kind": "SINGLE_UNIQUE", "entity": "node",
                                 "label": single["label"], "props": [single["property"]]})
    wanted = {d["key"]: d for d in declared}
    covering = [{"qid": a["qid"], "key": k} for a in accepted for k, w in wanted.items() if _covers(a, w)]
    for it in items:
        if it["query"] is None or it["status"] != "PLAN_BUILT" or parse_guarantee(it["query"]) or parse_constraint(it["query"]):
            continue
        usages = {"node": find_key_usages(it["query"])[0], "relationship": relationship_usages(it["query"])}
        for k, w in wanted.items():
            hits = [u for u in usages[w["entity"]] if u["label"] == w["label"] and u["property"] in w["props"]]
            if hits and {u["property"] for u in hits} == set(w["props"]):
                relies.append({"qid": it["id"], "key": k, "how": hits[0]["how"]})
    return {"declared": declared, "covering": covering, "relies": relies}


GUARANTEE_QUERY = """MATCH (df:File)-[:CONTAINS]->(s:Query {status:'REJECTED'})-[:DECLARES]->(g:Guarantee)<-[u:RELIES_ON]-(q:Query {status:'PLAN_BUILT'})
WHERE NOT EXISTS { (g)<-[:DECLARES]-(:Query {status:'PLAN_BUILT'}) }
MATCH (qf:File)-[c:CONTAINS]->(q)
RETURN DISTINCT g.key AS key, g.kind AS kind, g.entity AS entity, g.label AS label, g.props AS props,
       df.path AS decl_file, s.qid AS decl_qid, q.qid AS qid, qf.path AS file, c.line AS line, u.how AS how
ORDER BY key, decl_qid, file, line, qid"""


def add_graph(db, inputs: dict) -> None:
    if not inputs["declared"]:
        return
    db.execute("UNWIND $d AS x MERGE (:Guarantee {key:x.key, kind:x.kind, entity:x.entity, label:x.label, props:x.props})",
               {"d": inputs["declared"]})
    db.execute("UNWIND $d AS x MATCH (q:Query {qid:x.qid}), (g:Guarantee {key:x.key}) MERGE (q)-[:DECLARES]->(g)",
               {"d": inputs["declared"] + inputs["covering"]})
    if inputs["relies"]:
        db.execute("UNWIND $r AS x MATCH (q:Query {qid:x.qid}), (g:Guarantee {key:x.key}) CREATE (q)-[:RELIES_ON {how:x.how}]->(g)",
                   {"r": inputs["relies"]})


def risks_from_graph(db) -> list[dict]:
    """One entry per lost guarantee, assembled only from the rows the Relate graph returns."""
    out: dict = {}
    for row in db.execute(GUARANTEE_QUERY):
        r = out.setdefault(row["key"], {"kind": row["kind"], "entity": row["entity"], "label": row["label"],
                                        "properties": list(row["props"]),
                                        "rejected_declaration": {"qid": row["decl_qid"], "file": row["decl_file"]},
                                        "dependent_queries": []})
        dep = {"qid": row["qid"], "file": row["file"], "line": row["line"], "how": row["how"]}
        if dep not in r["dependent_queries"]:
            r["dependent_queries"].append(dep)
    return list(out.values())


def suggest_fix(r: dict) -> str | None:
    """Modern declaration built only from validated identifiers."""
    if not all(_IDENT.match(x) for x in [r["label"], *r["properties"]]):
        return None
    var = "n" if r["entity"] == "node" else "r"
    target = f"(n:{r['label']})" if r["entity"] == "node" else f"()-[r:{r['label']}]-()"
    members = ", ".join(f"{var}.{p}" for p in r["properties"])
    members = members if len(r["properties"]) == 1 else f"({members})"
    what = {NOT_NULL: "IS NOT NULL", NODE_KEY: "IS NODE KEY", UNIQUE: "IS UNIQUE"}[r["kind"]]
    return f"CREATE CONSTRAINT FOR {target} REQUIRE {members} {what}"


TITLES = {NOT_NULL: "mandatory property", NODE_KEY: "node key", UNIQUE: "composite uniqueness"}


def describe(r: dict) -> str:
    return f"{TITLES[r['kind']]} {r['label']}.({', '.join(r['properties'])})" if len(r["properties"]) > 1 \
        else f"{TITLES[r['kind']]} {r['label']}.{r['properties'][0]}"
