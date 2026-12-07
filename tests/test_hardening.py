"""Defects found by attacking the extractor and the CI gate; each one stays fixed."""
import os
import subprocess, sys
from pathlib import Path
import pytest
from relate_doctor.extract import extract
from relate_doctor.hidden_risk import parse_constraint

ROOT = Path(__file__).resolve().parent.parent


def scan(tmp_path, files):
    for name, content in files.items():
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    return [(f.text, f.reason) for f in extract([str(tmp_path)])["found"]]


def test_switch_cases_share_one_scope(tmp_path):
    src = "const q='RETURN 1'; switch(x){case 1: const q='RETURN 2'; break; case 2: s.run(q)}"
    assert scan(tmp_path, {"a.js": src}) == [("RETURN 2", None)]


@pytest.mark.parametrize("name,src", [
    ("a.js", "db.run('CREATE TABLE t(a int)'); db.query('DELETE FROM t'); db.execute('WITH x AS (SELECT 1) SELECT 1')"),
    ("a.py", "c.execute('CREATE TABLE t(a int)')\nc.execute('DELETE FROM t')\nc.execute('CREATE INDEX i ON t(a)')\n"),
])
def test_sql_is_not_planned_as_cypher(tmp_path, name, src):
    assert scan(tmp_path, {name: src}) == []


def test_cypher_that_looks_close_to_sql_is_still_planned(tmp_path):
    src = "CREATE INDEX i FOR (n:L) ON (n.p);\nWITH 1 AS x RETURN x;\nMATCH (n) DELETE n;\n"
    assert len(scan(tmp_path, {"a.cypher": src})) == 3
    assert len(scan(tmp_path / "j", {"a.js": "s.run('WITH 1 AS x RETURN x')"})) == 1


def test_config_json_and_arbitrary_lists_are_not_queries(tmp_path):
    assert scan(tmp_path, {"tsconfig.base.json": "{ // c\n}", ".vscode/settings.json": "{ // c\n}",
                           "tags.json": '["react", "dom"]', "terms.json": '[{"q": "shoes"}]'}) == []
    assert scan(tmp_path / "ok", {"saved.json": '["MATCH (n) RETURN n"]'}) == [("MATCH (n) RETURN n", None)]


def test_python_packages_named_build_or_coverage_are_not_skipped(tmp_path):
    found = scan(tmp_path, {"app/build/db.py": "s.run('RETURN 1')\n", "coverage/m.py": "s.run('RETURN 2')\n",
                            "web/dist/bundle.js": "s.run('RETURN 3')"})
    assert sorted(t for t, _ in found) == ["RETURN 1", "RETURN 2"]


def test_parser_limits_in_files_without_query_calls_are_not_findings(tmp_path):
    assert scan(tmp_path, {"a.tsx": "export const A = () => <span>Q & A</span>\n"}) == []
    found = scan(tmp_path / "b", {"b.tsx": "export const A = () => { s.run('RETURN 1'); return <span>Q & A {{{ </span>\n"})
    assert [r for _, r in found] == ["JS_SYNTAX_ERROR"]


def test_vue_components_with_queries_are_never_silent(tmp_path):
    found = scan(tmp_path, {"A.vue": "<script>import neo4j from 'neo4j-driver'; s.run(q)</script>", "B.vue": "<p>hi</p>"})
    assert found == [(None, "UNSUPPORTED_SOURCE:.vue")]


@pytest.mark.parametrize("query", ["CREATE CONSTRAINT ON (u:User) ASSERT (u.id) IS UNIQUE",
                                   "CREATE CONSTRAINT FOR (u:User) REQUIRE(u.id) IS UNIQUE"])
def test_parenthesised_single_property_uniqueness_is_read(query):
    assert (parse_constraint(query)["label"], parse_constraint(query)["property"]) == ("User", "id")


def test_the_action_never_imports_files_from_the_checked_project(tmp_path):
    assert " -P -m relate_doctor.ci_gate" in (ROOT / "action.yml").read_text(encoding="utf-8")
    (tmp_path / "relate.py").write_text('raise SystemExit("the checked project\'s file was imported")')
    (tmp_path / "q.cypher").write_text("MATCH (n) RETURN n;")
    run = subprocess.run([sys.executable, "-P", "-m", "relate_doctor.ci_gate", "q.cypher"], cwd=tmp_path,
                         env={**os.environ, "PYTHONPATH": str(ROOT)}, capture_output=True, text=True, timeout=120)
    assert run.returncode == 0, run.stdout + run.stderr


def test_planner_gate_works_without_sigalrm(monkeypatch, capsys):
    """Windows has no SIGALRM: the gate must still plan, and still enforce its time limit."""
    import io, json, signal, time
    from relate_doctor import worker
    monkeypatch.delattr(signal, "SIGALRM", raising=False)
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(["RETURN 1", "RETURN exists(n.p)"])))
    worker.main()
    assert [r["status"] for r in json.loads(capsys.readouterr().out)] == ["PLAN_BUILT", "REJECTED"]
    monkeypatch.setattr(worker, "check", lambda q: time.sleep(3))
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(["RETURN 1"])))
    worker.main(per_query_seconds=1)
    assert json.loads(capsys.readouterr().out)[0]["warnings"] == ["TIMEOUT"]


def test_non_ascii_query_text_survives_a_legacy_console(tmp_path):
    (tmp_path / "q.cypher").write_text("MATCH (n {name: 'Нурлан — ñ → 中'}) RETURN n;", encoding="utf-8")
    run = subprocess.run([sys.executable, "-m", "relate_doctor", "check", str(tmp_path), "--json",
                          "--store", str(tmp_path / "g.rl")], cwd=ROOT, capture_output=True, timeout=120,
                         env={**os.environ, "PYTHONIOENCODING": "cp1252"})
    assert run.returncode == 0, run.stderr.decode("utf-8", "replace")
    assert "Нурлан — ñ → 中" in run.stdout.decode("utf-8")
