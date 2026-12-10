"""The live page checks a visitor's own Cypher in the browser, the same way the Python tool does."""
import json, shutil, subprocess
from pathlib import Path
import pytest
from relate_doctor.hidden_risk import find_key_usages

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


def _demo_queries():
    rec = json.loads((ROOT / "docs" / "demo" / "data.js").read_text(encoding="utf-8")[len("window.RECORDED = "):].rstrip().rstrip(";"))
    return [i["query"] for i in rec["report"]["items"] if i["query"]]


@pytest.mark.skipif(not shutil.which("node"), reason="node not available")
def test_browser_check_matches_the_python_tool():
    queries = TRICKY + _demo_queries()
    payload = {"queries": queries, "files": [{"name": "pasted.cypher", "text": EXAMPLE}]}
    out = subprocess.run(["node", str(ROOT / "tests" / "live_own_driver.mjs")], input=json.dumps(payload),
                         capture_output=True, text=True, timeout=180)
    assert out.returncode == 0, out.stderr
    r = json.loads(out.stdout)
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
