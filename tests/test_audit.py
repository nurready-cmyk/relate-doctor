"""Defects found by reviewing the product as a hostile user and a demanding customer."""
import io, json, os, zipfile
import pytest
from relate_doctor.batch import run_batch
from relate_doctor.ci_gate import verdict
from relate_doctor.web.server import _safe_extract

OLD = "CREATE CONSTRAINT ON (u:User) ASSERT u.name IS UNIQUE;\n"


def check(tmp_path, files):
    for name, content in files.items():
        p = tmp_path / "project" / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    return run_batch([str(tmp_path / "project")], store=str(tmp_path / "s.rl"))


@pytest.mark.parametrize("schema,query", [
    (OLD, "MERGE (u:User:Admin {name:$n}) RETURN u;"),                      # several labels
    (OLD, "MERGE (u:User&Admin {name:$n}) RETURN u;"),
    (OLD, "MERGE (u:`User` {`name`:$n}) RETURN u;"),                        # quoted names
    (OLD, "MERGE (u:User {meta: {a: 1}, name: $n}) RETURN u;"),             # nested map before the key
    (OLD, "MATCH (u:User WHERE u.name = $n) RETURN u;"),                    # inline WHERE
    ("CREATE CONSTRAINT ON (u:`User`) ASSERT u.`name` IS UNIQUE;", "MERGE (u:User {name:$n}) RETURN u;"),
])
def test_hidden_risk_is_not_missed(tmp_path, schema, query):
    risks = check(tmp_path, {"s.cypher": schema, "q.cypher": query})["migration_map"]["hidden_risks"]
    assert [(r["label"], r["property"]) for r in risks] == [("User", "name")]


def test_nested_map_keys_are_not_the_nodes_keys(tmp_path):
    risks = check(tmp_path, {"s.cypher": OLD, "q.cypher": "MERGE (u:User {meta: {name: 1}}) RETURN u;"})
    assert risks["migration_map"]["hidden_risks"] == []


@pytest.mark.parametrize("name,content", [
    ("Repo.java", 'import org.neo4j.driver.Session;\nclass R { void f(Session s){ s.run("MATCH (n) RETURN n"); } }'),
    ("repo.go", 'func f(s Session) { s.Run(ctx, "MATCH (n) RETURN n", nil) }'),
    ("a.ipynb", json.dumps({"cells": [{"cell_type": "code", "source": ["session.run(\"MATCH (n) RETURN n\")"]}]})),
])
def test_unreadable_language_is_never_a_clean_result(tmp_path, name, content):
    rep = check(tmp_path, {"s.cypher": "RETURN 1;", name: content})
    assert rep["coverage"]["state"] == "PARTIAL" and rep["coverage"]["unread_files"][0].endswith(name)
    assert rep["planning"]["REVIEW_REQUIRED"] == 1
    assert "NOT checked" in verdict(rep, "rejected")[1]


def test_unrelated_java_is_not_reported(tmp_path):
    rep = check(tmp_path, {"s.cypher": "RETURN 1;", "A.java": 'class A { String s = "create a user"; }'})
    assert rep["coverage"]["state"] == "COMPLETE"


def test_one_pathological_file_does_not_stop_the_check(tmp_path):
    rep = check(tmp_path, {"ok.cypher": "RETURN 1;", "deep.py": "x = " + "'a'+" * 20000 + "'a'\n"})
    assert rep["planning"]["PLAN_BUILT"] == 1 and rep["coverage"]["state"] == "PARTIAL"


def test_link_leaving_the_project_is_not_read(tmp_path):
    (tmp_path / "secret.txt").write_text("TOPSECRET_TOKEN=abc;", encoding="utf-8")
    (tmp_path / "project").mkdir()
    try:
        os.symlink(tmp_path / "secret.txt", tmp_path / "project" / "leak.cypher")
    except OSError:
        pytest.skip("this system does not allow creating links")
    rep = check(tmp_path, {"q.cypher": "RETURN 1;"})
    assert "TOPSECRET" not in json.dumps(rep) and rep["coverage"]["unread_files"][0].endswith("leak.cypher")


def test_upload_of_a_real_repository_skips_what_it_cannot_use(tmp_path):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as zf:
        for i in range(2100):
            zf.writestr(f"img/{i}.png", "x")
        zf.writestr("node_modules/lib/index.js", "x")
        zf.writestr("src/q.cypher", "RETURN 1;")
    with zipfile.ZipFile(data) as zf:
        assert _safe_extract(zf, tmp_path) == 1
    assert [p.name for p in tmp_path.rglob("*") if p.is_file()] == ["q.cypher"]


def test_package_install_lists_everything_requirements_does():
    """`pip install .` used to produce a package without the web app, the parsers or the Relate docs."""
    import tomllib
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    pinned = [l for l in (root / "requirements.txt").read_text(encoding="utf-8").splitlines() if l and not l.startswith("#")]
    assert project["project"]["dependencies"] == [l.split()[0] for l in pinned]
    assert {"relate_doctor.web", "relate_doctor.knowledge", "relate_doctor.demo"} <= set(project["tool"]["setuptools"]["packages"])


@pytest.mark.parametrize("name,content", [
    ("Repo.java", 'import org.neo4j.driver.Session;\nclass R { void f(Session s){ s.run("MATCH (n) RETURN n"); } }'),
    ("app.py", "def f(session, q):\n    session.run(q)\n"),
    ("broken.py", "def (:\n"),
])
def test_gate_stays_red_when_the_planner_saw_nothing(tmp_path, name, content):
    ok, why = verdict(check(tmp_path, {name: content}), "rejected")
    assert not ok and "nothing was checked" in why
