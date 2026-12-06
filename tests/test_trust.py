"""Trust guarantees: the planner sees the exact source text, an empty scan is never a clean result,
and uncertainty in the hidden-risk analysis stays visible."""
from relate_doctor import cli
from relate_doctor.batch import run_batch
from relate_doctor.hidden_risk import analyze, find_key_usages

QUERY = "MATCH (n:City) // keep this comment\nWHERE n.name = 'New  York'\nRETURN n"


def test_planner_gets_exact_source_text(tmp_path):
    (tmp_path / "q.cypher").write_text(QUERY + ";\n")
    rep = run_batch([str(tmp_path)], store=str(tmp_path / "s.rl"))
    q = rep["items"][0]["query"]
    assert "'New  York'" in q            # double space inside a string literal survives
    assert ")" in q and "\nWHERE" in q and "\nRETURN" in q   # line breaks survive (the extractor drops comments, never joins lines)


def test_distinct_whitespace_variants_are_not_merged(tmp_path):
    (tmp_path / "a.cypher").write_text("MATCH (n) RETURN n;\nMATCH  (n)  RETURN n;\n")
    rep = run_batch([str(tmp_path)], store=str(tmp_path / "s.rl"))
    assert rep["extraction"]["static_found"] == 2 and rep["extraction"]["unique_static"] == 2


def test_missing_path_is_a_tool_error(capsys):
    assert cli.main(["check", "/definitely/not/here"]) == 1
    assert "path does not exist" in capsys.readouterr().err


def test_empty_directory_is_not_green(tmp_path, capsys):
    code = cli.main(["check", str(tmp_path), "--json", "--store", str(tmp_path / "s.rl")])
    assert code == 11
    assert '"state": "NO_SUPPORTED_FILES"' in capsys.readouterr().out


def test_supported_files_without_queries_are_not_green(tmp_path, capsys):
    (tmp_path / "app.py").write_text("print('no cypher here')\n")
    code = cli.main(["check", str(tmp_path), "--json", "--store", str(tmp_path / "s.rl")])
    assert code == 11
    assert '"state": "NO_QUERIES_FOUND"' in capsys.readouterr().out


def test_complete_scan_keeps_old_exit_codes(tmp_path):
    (tmp_path / "ok.cypher").write_text("MATCH (n:User) RETURN n;\n")
    assert cli.main(["check", str(tmp_path), "--store", str(tmp_path / "s.rl")]) == 0
    (tmp_path / "bad.cypher").write_text("MATCH (n) WHERE exists(n.name) RETURN n;\n")
    assert cli.main(["check", str(tmp_path), "--store", str(tmp_path / "s2.rl")]) == 10


def test_hidden_risk_keeps_unresolved_reasons():
    query = "MATCH (a:Order), (a:User) WHERE a.id = 1 RETURN a"
    _, reasons = find_key_usages(query)
    assert reasons, "fixture must trigger an unresolved reason"
    items = [{"id": 1, "query": query, "status": "PLAN_BUILT", "locations": [{"file": "x.py", "line": 3}]}]
    out = analyze(items)
    assert any("could not be resolved" in r["reason"] and r["locations"][0]["file"] == "x.py"
               for r in out["review_required"])
