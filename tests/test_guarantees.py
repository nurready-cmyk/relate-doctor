"""Mandatory properties, node keys and composite uniqueness that silently disappear."""
import pytest
from relate_doctor.batch import run_batch
from relate_doctor.guarantees import parse_guarantee, relationship_usages


@pytest.mark.parametrize("query,expected", [
    ("CREATE CONSTRAINT ON (u:User) ASSERT exists(u.email)", ("MANDATORY_PROPERTY", "node", "User", ["email"])),
    ("CREATE CONSTRAINT ON ()-[r:RATED]-() ASSERT exists(r.rating)", ("MANDATORY_PROPERTY", "relationship", "RATED", ["rating"])),
    ("CREATE CONSTRAINT c FOR (u:User) REQUIRE u.email IS NOT NULL", ("MANDATORY_PROPERTY", "node", "User", ["email"])),
    ("CREATE CONSTRAINT ON (u:User) ASSERT (u.b, u.a) IS NODE KEY", ("NODE_KEY", "node", "User", ["a", "b"])),
    ("CREATE CONSTRAINT ON (u:User) ASSERT (u.a, u.b) IS UNIQUE", ("COMPOSITE_UNIQUENESS", "node", "User", ["a", "b"])),
])
def test_forms_are_read(query, expected):
    g = parse_guarantee(query)
    assert (g["kind"], g["entity"], g["label"], g["props"]) == expected


@pytest.mark.parametrize("query", [
    "CREATE CONSTRAINT ON (u:User) ASSERT u.id IS UNIQUE",        # handled by the uniqueness check
    "// CREATE CONSTRAINT ON (u:User) ASSERT exists(u.email)",
    "RETURN 'CREATE CONSTRAINT ON (u:User) ASSERT exists(u.email)'",
    "CREATE CONSTRAINT ON (u:User) ASSERT exists(x.email)",       # another variable: never guessed
])
def test_other_text_is_not_a_guarantee(query):
    assert parse_guarantee(query) is None


def test_relationship_usages_never_guess_between_types():
    assert relationship_usages("MATCH ()-[r:A|B]->() RETURN r.x") == []
    assert {(u["label"], u["property"]) for u in relationship_usages("MERGE (a)-[r:RATED]->(b) SET r.rating = 1")} == {("RATED", "rating")}


def project(tmp_path, schema, queries):
    (tmp_path / "schema.cypher").write_text(schema)
    (tmp_path / "queries.cypher").write_text(queries)
    return run_batch([str(tmp_path)], store=str(tmp_path / "g.rl"))["migration_map"]


QUERIES = """MATCH (u:User) WHERE u.email = $e RETURN u;
MERGE (a:User {id: 1})-[r:RATED]->(m:Movie {id: 2}) SET r.rating = 5;
MATCH (p:Person {first: $f, last: $l}) RETURN p;
MATCH (p:Person {first: $f}) RETURN p;
"""


def test_lost_guarantees_are_answered_by_the_graph(tmp_path):
    m = project(tmp_path, """CREATE CONSTRAINT ON (u:User) ASSERT exists(u.email);
CREATE CONSTRAINT ON ()-[r:RATED]-() ASSERT exists(r.rating);
CREATE CONSTRAINT ON (p:Person) ASSERT (p.first, p.last) IS NODE KEY;
""", QUERIES)
    found = {(r["kind"], r["label"], tuple(r["properties"])): len(r["dependent_queries"]) for r in m["guarantee_risks"]}
    assert found == {("MANDATORY_PROPERTY", "User", ("email",)): 1, ("MANDATORY_PROPERTY", "RATED", ("rating",)): 1,
                     ("NODE_KEY", "Person", ("first", "last")): 1}   # the query using only `first` does not count
    assert all(r["remediation"]["verification"] == "PLAN_BUILT" for r in m["guarantee_risks"])
    assert m["hidden_risk_review_required"] == []


def test_an_accepted_stronger_declaration_removes_the_risk(tmp_path):
    m = project(tmp_path, """CREATE CONSTRAINT ON (u:User) ASSERT exists(u.email);
CREATE CONSTRAINT FOR (u:User) REQUIRE u.email IS NODE KEY;
""", QUERIES)
    assert m["guarantee_risks"] == []


def test_accepted_single_node_key_covers_rejected_uniqueness(tmp_path):
    m = project(tmp_path, """CREATE CONSTRAINT ON (u:User) ASSERT u.email IS UNIQUE;
CREATE CONSTRAINT FOR (u:User) REQUIRE u.email IS NODE KEY;
""", QUERIES)
    assert m["hidden_risks"] == []


def test_web_headline_counts_every_lost_guarantee():
    """Seen on neo4j-movies-template: four guarantees were lost and the headline said "one"."""
    import re, shutil, subprocess
    from pathlib import Path
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    app = (Path(__file__).resolve().parent.parent / "relate_doctor/web/static/app.js").read_text(encoding="utf-8")
    function = re.search(r"function headline\(rep\) \{.*?\n\}\n", app, re.S).group(0)
    script = ("const risks=r=>r.u, otherRisks=r=>r.o, count=(n,a,b)=>n+' '+(n===1?a:b);" + function +
              "const rep=(u,o)=>({u:Array(u).fill(0),o:Array(o).fill(0),planning:{PLAN_BUILT:36,REJECTED:7,REVIEW_REQUIRED:20},"
              "extraction:{static_found:45},coverage:{state:'COMPLETE'},items:[]});"
              "console.log([headline(rep(3,1)),headline(rep(1,0)),headline(rep(0,1))].join('|'))")
    out = subprocess.run([node, "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
    four, uniqueness_only, other_only = out.stdout.strip().split("|")
    assert "4 guarantees" in four and "one guarantee" in uniqueness_only and "one guarantee" in other_only
