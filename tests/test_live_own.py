"""The live page checks a visitor's own Cypher in the browser, the same way the Python tool does."""
import json, shutil, subprocess
from pathlib import Path
import pytest
from relate_doctor.hidden_risk import find_key_usages
from relate_doctor.unprotected import UNPROTECTED_QUERY, _declared, merge_keys

ROOT = Path(__file__).resolve().parent.parent

TRICKY = [
    "MATCH (u:User {username: $name}) RETURN u",
    "MERGE (d:Document {fileName: $f}) SET d.status = 'New' RETURN d",
    "MATCH (a:Person:Actor {id: $id})-[:ACTED_IN]->(m:Movie) WHERE m.title = $t RETURN a",
    "MATCH (n:A&B {k: 1, nested: {x: 2}, list: [{y: 3}]}) RETURN n",
    "MATCH (u:User) WHERE u.email = $e SET u.`last` = timestamp() RETURN u",
    "MATCH (x:A) MATCH (x:B) WHERE x.p = 1 RETURN x",
    "OPTIONAL MATCH (o:Order {id: $id}) CREATE (p:Payment {ref: $r}) RETURN o, p",
    "MATCH (n:`User` {`name`: 'a;b'}) // MATCH (z:Zed {q: 1})\nRETURN n",
    "UNWIND $rows AS row MERGE (c:City {name: row.name}) SET c.pop = row.pop",
    "MATCH (n:User WHERE n.age > 3) RETURN n",
    "MERGE (d:Document {fileName: $f, source: $s}) RETURN d",
    "MERGE (a:Person {id: 1})-[:KNOWS]->(b:Person {id: 2})",
    "MERGE p = (c:City:Place {name: $n, meta: {x: 1}}) RETURN p",
    "MERGE (n:Tag $props)",
    "CREATE CONSTRAINT FOR (d:Document) REQUIRE (d.fileName, d.source) IS UNIQUE",
    "CREATE CONSTRAINT ON (p:Person) ASSERT (p.id, p.name) IS NODE KEY",
    "CREATE CONSTRAINT k FOR (p:Person) REQUIRE p.id IS NODE KEY",
    "CREATE CONSTRAINT FOR (p:Person) REQUIRE p.id IS NOT NULL",
]

EXAMPLE = """// schema
CREATE CONSTRAINT ON (u:User) ASSERT u.username IS UNIQUE;
CREATE CONSTRAINT movie_id FOR (m:Movie) REQUIRE m.id IS UNIQUE;
CREATE CONSTRAINT ON (g:Genre) ASSERT g.id IS UNIQUE;
CREATE CONSTRAINT genre_key FOR (g:Genre) REQUIRE g.id IS NODE KEY;
// queries
MATCH (u:User {username: $username}) RETURN u;
CREATE (u:User {id: $id, username: $username}) RETURN u;
MATCH (m:Movie {id: $id}) RETURN m;
MATCH (g:Genre {id: $id}) RETURN g;
MATCH (n:User) WHERE exists(n.email) RETURN n;
"""


LITERALS = [
    ['tx.run("MATCH (n) " "RETURN n")\nx = "a" + y\n# "MATCH (z)"\nq = f"MATCH (n {{id: {i}}})"\n', "py"],
    ["s.run('MATCH (a) ' +\n  'RETURN a'); s.run(`MATCH (b) WHERE b.x = ${v}`) // 'not this'\nconst t = \"it's\";", "js"],
    ['q = """\nMATCH (u:User)\nRETURN u\n"""\nb = b"bytes"\nr = r"C:\\path"', "py"],
]


def _demo_queries():
    rec = json.loads((ROOT / "docs" / "demo" / "data.js").read_text(encoding="utf-8")[len("window.RECORDED = "):].rstrip().rstrip(";"))
    return [i["query"] for i in rec["report"]["items"] if i["query"]]


@pytest.mark.skipif(not shutil.which("node"), reason="node not available")
def test_browser_check_matches_the_python_tool():
    queries = TRICKY + _demo_queries()
    shop = ROOT / "examples" / "shop_app"
    project = [{"name": p.relative_to(shop).as_posix(), "text": p.read_text(encoding="utf-8")}
               for p in sorted(shop.rglob("*")) if p.is_file()]
    payload = {"queries": queries, "files": [{"name": "pasted.cypher", "text": EXAMPLE}], "project": project,
               "literals": LITERALS}
    out = subprocess.run(["node", str(ROOT / "tests" / "live_own_driver.mjs")], input=json.dumps(payload),
                         capture_output=True, text=True, timeout=180)
    assert out.returncode == 0, out.stderr
    r = json.loads(out.stdout)
    assert r["unprotectedQuery"] == UNPROTECTED_QUERY
    for q, keys, decl in zip(queries, r["merge"], r["declared"]):
        assert keys == merge_keys(q), q
        py = _declared(q)
        assert decl == (None if py is None else {"label": py["label"], "props": sorted(py["props"])}), q
    # the pasted example: CREATE (u:User ...) is no MERGE, so it raises no undeclared rule
    assert r["ownUndeclared"] == []
    for q, js in zip(queries, r["usages"]):
        py, unresolved = find_key_usages(q)
        assert js == {"usages": py, "unresolved": unresolved}, q
    assert r["split"] == [2, 3, 4, 5, 7, 8, 9, 10, 11]
    own = r["own"]
    assert own["counts"] == {"PLAN_BUILT": 6, "REJECTED": 3, "REVIEW_REQUIRED": 0}
    # User.username: rejected 4.x declaration, two accepted queries rely on it. Genre.id is covered by
    # an accepted node key, Movie.id by an accepted declaration: neither is a risk.
    assert own["risks"] == [{"key": "User.username", "qids": ["q5", "q6"], "hows": ["MATCH", "CREATE"],
                             "fix": "CREATE CONSTRAINT user_username IF NOT EXISTS FOR (n:User) REQUIRE n.username IS UNIQUE",
                             "fixStatus": "PLAN_BUILT"}]


@pytest.mark.skipif(not shutil.which("node"), reason="node not available")
def test_browser_check_of_the_demo_shop_matches_the_cli():
    """The live page reads the demo shop's files and gets the CLI's numbers and its hidden risk."""
    shop = ROOT / "examples" / "shop_app"
    project = [{"name": p.relative_to(shop).as_posix(), "text": p.read_text(encoding="utf-8")}
               for p in sorted(shop.rglob("*")) if p.is_file()]
    out = subprocess.run(["node", str(ROOT / "tests" / "live_own_driver.mjs")],
                         input=json.dumps({"queries": [], "files": [{"name": "pasted", "text": ""}], "project": project, "literals": LITERALS}),
                         capture_output=True, text=True, timeout=180)
    assert out.returncode == 0, out.stderr
    r = json.loads(out.stdout)
    rec = json.loads((ROOT / "docs" / "demo" / "data.js").read_text(encoding="utf-8")[len("window.RECORDED = "):].rstrip().rstrip(";"))
    assert r["project"]["counts"] == rec["report"]["planning"]          # 46 / 10 / 3, as the Python run
    cli = rec["report"]["migration_map"]["hidden_risks"]
    assert [x["key"] for x in r["project"]["risks"]] == [f"{h['label']}.{h['property']}" for h in cli]
    cli_deps = sorted({f"{u['locations'][0]['file'].replace('examples/shop_app/', '')}:{u['locations'][0]['line']}" for u in cli[0]["dependent_queries"]})
    assert r["project"]["risks"][0]["deps"] == cli_deps
    assert r["literals"] == [
        [["MATCH (n) RETURN n", 1, False], ["a", 2, True], ["MATCH (n {{id: {i}}})", 4, True]],
        [["MATCH (a) RETURN a", 1, False], ["MATCH (b) WHERE b.x = ${v}", 2, True], ["it's", 3, False]],
        [["\nMATCH (u:User)\nRETURN u\n", 1, False], ["C:\\path", 6, False]],
    ]
