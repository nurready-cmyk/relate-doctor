"""Undeclared rules: MERGE keys that no constraint protects (advice, never a blocker)."""
from relate_doctor.batch import run_batch
from relate_doctor.ci_gate import summary
from relate_doctor.cli import exit_code, render
from relate_doctor.unprotected import merge_keys


def check(tmp_path, **files):
    project = tmp_path / "app"
    project.mkdir()
    for name, text in files.items():
        (project / name.replace("_", ".")).write_text(text, encoding="utf-8")
    return run_batch([str(project)], store=str(tmp_path / "g.rl"))


def keys(rep):
    return [(r["label"], r["properties"]) for r in rep["migration_map"]["unprotected_keys"]]


def test_a_merge_key_with_no_constraint_is_reported_with_a_planner_checked_suggestion(tmp_path):
    rep = check(tmp_path, q_cypher="MERGE (d:Document {fileName: $f}) SET d.size = $s;")
    assert keys(rep) == [("Document", ["fileName"])]
    assert rep["migration_map"]["unprotected_keys"][0]["suggestion"] == {
        "constraint": "CREATE CONSTRAINT FOR (n:Document) REQUIRE n.fileName IS UNIQUE", "verification": "PLAN_BUILT"}
    assert exit_code(rep) == 0                       # advice never changes the verdict
    assert "[ADVICE]" in render(rep) and "Document.fileName" in summary(rep, True, "ok")


def test_a_declared_key_is_not_reported(tmp_path):
    rep = check(tmp_path, s_cypher="CREATE CONSTRAINT FOR (u:User) REQUIRE u.name IS UNIQUE;",
                q_cypher="MERGE (u:User {name: $n, age: $a});")
    assert keys(rep) == []


def test_a_rejected_declaration_is_a_hidden_risk_not_an_undeclared_rule(tmp_path):
    rep = check(tmp_path, s_cypher="CREATE CONSTRAINT ON (u:User) ASSERT u.name IS UNIQUE;",
                q_cypher="MERGE (u:User {name: $n});")
    assert keys(rep) == [] and len(rep["migration_map"]["hidden_risks"]) == 1


def test_an_unreadable_schema_statement_silences_its_labels(tmp_path):
    rep = check(tmp_path, s_cypher="CALL apoc.schema.assert({}, {User: ['name']});",
                q_cypher="MERGE (u:User {name: $n});\nMERGE (t:Tag {name: $t});")
    assert keys(rep) == [("Tag", ["name"])]


def test_only_a_single_node_merge_is_read():
    assert merge_keys("MERGE (a:A {k: 1})-[:R]->(b:B)") == []
    assert merge_keys("MERGE (a)-[:R]->(b:B {k: 1})") == []
    assert merge_keys("MATCH (a:A {k: 1}) CREATE (:B {k: 2})") == []
    assert merge_keys("MERGE (a:A $props)") == []
    assert merge_keys("RETURN 'MERGE (a:A {k: 1})'") == []
    assert merge_keys("MERGE p = (a:A {k: 1, m: {x: 2}}) RETURN p") == [{"labels": ["A"], "props": ["k", "m"]}]
