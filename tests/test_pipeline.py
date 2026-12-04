import json, textwrap
from pathlib import Path
import pytest
from relate_doctor.explain_gate import check, PLAN_BUILT, REJECTED, REVIEW_REQUIRED
from relate_doctor.extract import extract, looks_like_cypher
from relate_doctor.batch import run_batch, gate_many
from relate_doctor.cli import main, exit_code
import relate


# ---------- EXPLAIN gate ----------
def test_plan_built_has_structured_data():
    r = check("MATCH (n:Person) RETURN n")
    assert r["status"] == PLAN_BUILT and "ProduceResults" in r["plan_operators"]


def test_rejected_has_engine_fields():
    r = check("MATCH (n) WHERE exists(n.x) RETURN n")
    assert r["status"] == REJECTED and r["error"]["kind"] == "InvalidPropertyExistence" and r["error"]["gql_status"] == "42N06"


def test_missing_parameter_is_warning_not_error():
    r = check("MATCH (u:User) WHERE u.s = $s RETURN u")
    assert r["status"] == PLAN_BUILT and "MISSING_PARAMETERS" in r["warnings"]


def test_warnings_are_separate_from_status():
    assert check("MATCH (a),(b) RETURN a,b")["warnings"] == ["CARTESIAN_PRODUCT"]
    assert "DEPRECATED_FEATURE" in check("MATCH (n) RETURN id(n)")["warnings"]


def test_profile_is_never_run():
    assert check("PROFILE MATCH (n) RETURN n")["status"] == REVIEW_REQUIRED


def test_explain_does_not_execute_writes():
    db = relate.Database(":memory:")
    db.execute("CREATE (:Keep {v:1})")
    before = db.node_count()
    for q in ["CREATE (:X)", "MATCH (n) DETACH DELETE n", "MATCH (n) SET n.v = 2"]:
        db.execute("EXPLAIN " + q)
    assert db.node_count() == before


def test_explain_does_not_read_files_or_network():
    # a real run of these fails with "file unavailable"; EXPLAIN builds a plan without touching them
    for q in ["LOAD CSV FROM 'file:///no/such/file.csv' AS r RETURN r", "LOAD CSV FROM 'http://127.0.0.1:9/x.csv' AS r RETURN r"]:
        assert check(q)["status"] == PLAN_BUILT


def test_gate_deterministic():
    q = "MATCH (u:User) WHERE u.s = $s RETURN u"
    assert check(q) == check(q)


# ---------- extraction ----------
def test_cypher_split_respects_strings_and_lines(tmp_path):
    f = tmp_path / "a.cypher"
    f.write_text("// header\nMATCH (n) RETURN n;\nCREATE (:A {t:'x;y'});\n")
    found = extract([str(f)])["found"]
    assert [x.line for x in found] == [2, 3] and "x;y" in found[1].text


def test_python_static_dynamic_and_sql(tmp_path):
    f = tmp_path / "b.py"
    f.write_text(textwrap.dedent('''
        def f(db, lbl, q):
            db.execute("MATCH (p:Person) RETURN p")
            db.execute(f"MATCH (p:{lbl}) RETURN p")
            db.run(q)
            cur.execute("SELECT 1")
    '''))
    r = extract([str(f)])
    static = [x for x in r["found"] if x.text]
    dyn = [x for x in r["found"] if not x.text]
    assert len(static) == 1 and static[0].line == 3
    assert len(dyn) == 2 and all(d.reason.startswith("DYNAMIC_QUERY") for d in dyn)
    assert r["skipped_non_cypher"] == 1


def test_json_inputs(tmp_path):
    f = tmp_path / "c.json"
    f.write_text(json.dumps({"queries": ["RETURN 1", {"query": "MATCH (n) RETURN n"}]}))
    assert [x.text for x in extract([str(f)])["found"]] == ["RETURN 1", "MATCH (n) RETURN n"]


def test_looks_like_cypher():
    assert looks_like_cypher("MATCH (n) RETURN n") and not looks_like_cypher("SELECT * FROM t")


# ---------- batch / report ----------
@pytest.fixture()
def project(tmp_path):
    (tmp_path / "q.cypher").write_text("MATCH (n) RETURN n;\nMATCH (n) RETURN n;\nMATCH (n) WHERE exists(n.p) RETURN n;\nCREATE CONSTRAINT ON (p:P) ASSERT p.id IS UNIQUE;\n")
    (tmp_path / "a.py").write_text('def f(db, l):\n    db.execute("CALL gds.pageRank.stream(\'g\') YIELD nodeId RETURN nodeId")\n    db.execute(f"MATCH (n:{l}) RETURN n")\n')
    return tmp_path


def test_dedupe_keeps_all_locations(project):
    rep = run_batch([str(project)], store=str(project / "g.rl"))
    dup = [i for i in rep["items"] if i["query"] == "MATCH (n) RETURN n"][0]
    assert len(dup["locations"]) == 2
    assert rep["extraction"]["unique_static"] == 4 and rep["extraction"]["dynamic_unresolved"] == 1


def test_report_has_separate_metrics_and_no_percentage(project):
    rep = run_batch([str(project)], store=str(project / "g.rl"))
    assert set(rep) >= {"extraction", "planning", "unresolved_dependencies", "fixes", "limitations"}
    assert "percent" not in json.dumps(rep).lower() and "%" not in json.dumps(rep["planning"])
    assert rep["planning"] == {"PLAN_BUILT": 1, "REJECTED": 3, "REVIEW_REQUIRED": 1}


def test_diagnosis_never_claims_cause(project):
    rep = run_batch([str(project)], store=str(project / "g.rl"))
    rej = [i for i in rep["items"] if i["status"] == REJECTED]
    assert rej and all(i["diagnosis"]["explains_cause"] == "NOT_ESTABLISHED" for i in rej)


def test_verified_fix_has_separate_status_and_semantics_flag(project):
    rep = run_batch([str(project)], store=str(project / "g.rl"))
    fx = [i["remediation"] for i in rep["items"] if i["remediation"]]
    assert fx and all(f["verification"] == "PLAN_BUILT" and f["semantic_equivalence"] == "NOT_CHECKED" for f in fx)
    assert rep["fixes"]["proposed"] == len(fx)


def test_dynamic_query_content_is_never_invented(project):
    rep = run_batch([str(project)], store=str(project / "g.rl"))
    dyn = [i for i in rep["items"] if "DYNAMIC_QUERY" in i["warnings"]]
    assert dyn and all(i["query"] is None and i["status"] == REVIEW_REQUIRED for i in dyn)


def test_report_reproducible(project):
    a = run_batch([str(project)], store=str(project / "g1.rl"))
    b = run_batch([str(project)], store=str(project / "g2.rl"))
    assert a == b


# ---------- CLI ----------
def test_cli_exit_codes(tmp_path, capsys):
    ok = tmp_path / "ok.cypher"; ok.write_text("MATCH (n) RETURN n;")
    assert main(["check", str(ok), "--json"]) == 0
    bad = tmp_path / "bad.cypher"; bad.write_text("MATCH (n) WHERE exists(n.x) RETURN n;")
    assert main(["check", str(bad), "--json"]) == 10
    dyn = tmp_path / "d.py"; dyn.write_text("def f(db,q):\n    db.run(q)\n")
    assert main(["check", str(dyn), "--json"]) == 11
    capsys.readouterr()


def test_cli_json_is_valid(tmp_path, capsys):
    f = tmp_path / "x.cypher"; f.write_text("MATCH (n) RETURN n;")
    main(["check", str(f), "--json"])
    assert json.loads(capsys.readouterr().out)["planning"]["PLAN_BUILT"] == 1


def test_worker_timeout_fallback_marks_review():
    out = gate_many(["MATCH (n) RETURN n"], timeout=0)  # impossible deadline
    assert out[0]["status"] == REVIEW_REQUIRED


# ---------- DocSection evidence chain (Error -> DocSection -> ADR -> later ADR) ----------
ROOT_DOCS = Path("vendor/relate-docs")


@pytest.fixture(scope="module")
def graph(tmp_path_factory):
    from relate_doctor.graph import build
    return build(ROOT_DOCS / "adr", str(tmp_path_factory.mktemp("g") / "g.rl"), docs_dir=ROOT_DOCS)


def test_doc_sections_in_graph(graph):
    n = next(iter(graph.execute("MATCH (d:DocSection) RETURN count(d) AS n")))["n"]
    assert n > 100


def test_traversal_depth_chain_has_source_and_adr(graph):
    from relate_doctor.diagnose import doc_evidence
    rows = doc_evidence(graph, "TraversalDepthExceeded")
    assert any(r["file"] == "limitations.md" and r["heading"] == "Traversal depth" and r["adr"].startswith("0466") for r in rows)
    assert all(r["excerpt"] and r["line"] for r in rows)


def test_excerpt_literally_contains_error_kind(graph):
    from relate_doctor.diagnose import doc_evidence
    for kind in ("TraversalDepthExceeded", "DatabaseNotFound", "UnsupportedCypherVersion"):
        rows = doc_evidence(graph, kind)
        assert rows and all(kind in r["excerpt"] for r in rows)


def test_no_doc_evidence_for_unnamed_kind(graph):
    from relate_doctor.diagnose import doc_evidence
    assert doc_evidence(graph, "NoSuchKindAnywhere") == []
    assert doc_evidence(graph, "ParseError") == []


def test_generic_syntax_code_never_used_as_evidence(graph):
    from relate_doctor.diagnose import doc_evidence_by_code
    assert doc_evidence_by_code(graph, "42N06") == []      # umbrella code shared by many kinds
    assert doc_evidence_by_code(graph, None) == []


def test_specific_code_finds_official_section(graph):
    from relate_doctor.diagnose import doc_evidence_by_code
    rows = doc_evidence_by_code(graph, "51N27")
    assert any(r["file"] == "limitations.md" for r in rows)


def test_report_carries_official_sections(tmp_path):
    f = tmp_path / "d.cypher"; f.write_text("MATCH p=(a)-[*1..5000]->(b) RETURN p;")
    rep = run_batch([str(f)], store=str(tmp_path / "g.rl"))
    d = rep["items"][0]["diagnosis"]
    assert d["evidence_level"].startswith("official_section_names_error")
    assert d["official_sections"] and d["explains_cause"] == "NOT_ESTABLISHED"


def test_check_never_modifies_tracked_store(tmp_path, monkeypatch):
    import hashlib
    from relate_doctor import batch
    tracked = batch.ROOT / "store" / "relate_doctor.rl"
    before = hashlib.sha256(tracked.read_bytes()).hexdigest()
    f = tmp_path / "x.cypher"; f.write_text("MATCH (n) RETURN n;")
    run_batch([str(f)])                      # default store location
    assert hashlib.sha256(tracked.read_bytes()).hexdigest() == before
    assert (batch.ROOT / ".cache" / "relate_doctor.rl").exists()


def test_build_store_command(tmp_path, capsys):
    target = tmp_path / "s.rl"
    assert main(["build-store", "--store", str(target)]) == 0
    db = relate.connect(str(target))
    assert next(iter(db.execute("MATCH (a:Adr) RETURN count(a) AS n")))["n"] == 674


# ---------- demo project: pinned results (Relate 1.4.0) ----------
def test_size_pattern_fix_handles_both_arrow_directions():
    from relate_doctor.fixes import suggest
    for q in ("MATCH (p) WHERE size((p)-[:R]->()) > 1 RETURN p", "MATCH (p) WHERE size((p)<-[:R]-()) > 1 RETURN p"):
        fx = suggest(q, "UnexpectedSyntax", lambda t: check(t)["status"])
        assert fx and fx["verification"] == PLAN_BUILT and "COUNT {" in fx["fixed_query"]


def test_items_are_ordered_by_file_and_line(tmp_path):
    (tmp_path / "a.py").write_text('def f(db):\n    db.run("MATCH (a) RETURN a")\n    db.run("MATCH (b) RETURN b")\n')
    rep = run_batch([str(tmp_path)], store=str(tmp_path / "g.rl"))
    lines = [i["locations"][0]["line"] for i in rep["items"]]
    assert lines == sorted(lines)


@pytest.fixture(scope="module")
def shop_report(tmp_path_factory):
    return run_batch(["examples/shop_app"], store=str(tmp_path_factory.mktemp("s") / "g.rl"))


def test_shop_app_extraction_counts(shop_report):
    e = shop_report["extraction"]
    assert (e["files_scanned"], e["static_found"], e["unique_static"], e["dynamic_unresolved"], e["non_cypher_skipped"]) == (7, 58, 56, 3, 1)


def test_shop_app_planning_counts(shop_report):
    assert shop_report["planning"] == {"PLAN_BUILT": 46, "REJECTED": 10, "REVIEW_REQUIRED": 3}


def test_shop_app_rejected_kinds(shop_report):
    kinds = sorted(i["diagnosis"]["error_kind"] for i in shop_report["items"] if i["status"] == REJECTED)
    assert kinds == sorted(["UnsupportedAdministrationCommand", "DatabaseNotFound", "ProcedureNotFound", "InvalidPropertyExistence",
                            "UnexpectedSyntax", "UnknownFunction", "ProcedureNotFound", "ParseError", "TraversalDepthExceeded", "ProcedureNotFound"])


def test_shop_app_dedupes_repeated_query_across_files(shop_report):
    rep = [i for i in shop_report["items"] if i["query"] == "MATCH (p:Product {sku: $sku}) RETURN p"]
    assert len(rep) == 1 and len(rep[0]["locations"]) == 3


def test_shop_app_apoc_addlabels_is_not_flagged(shop_report):
    q = [i for i in shop_report["items"] if i["query"] and "apoc.create.addLabels" in i["query"]]
    assert q and q[0]["status"] == PLAN_BUILT      # a static 'apoc = error' rule would be wrong here


def test_shop_app_dynamic_queries_not_invented(shop_report):
    dyn = [i for i in shop_report["items"] if "DYNAMIC_QUERY" in i["warnings"]]
    assert len(dyn) == 3 and all(i["query"] is None for i in dyn)


def test_shop_app_fixes_are_planner_verified(shop_report):
    fx = [i["remediation"] for i in shop_report["items"] if i["remediation"]]
    assert len(fx) == 3 and all(f["verification"] == PLAN_BUILT for f in fx)
    assert shop_report["fixes"] == {"proposed": 3, "verified_plan_built": 3}


# ---------- migration map: the user's project inside the graph ----------
def test_migration_map_top_blockers(shop_report):
    top = {r["blocker"]: (r["queries"], r["files"], r["with_verified_fix"]) for r in shop_report["migration_map"]["top_blockers"]}
    assert top["Some apoc.* procedures/functions not provided"] == (2, 2, 0)
    assert top["Neo4j 4.x constraint syntax"] == (1, 1, 1)
    assert sum(q for q, _, _ in top.values()) == shop_report["planning"]["REJECTED"]


def test_migration_map_files_unblocked(shop_report):
    u = {r["blocker"]: r["files_without_other_rejections"] for r in shop_report["migration_map"]["files_unblocked_if_resolved"]}
    assert u["Neo4j 4.x constraint syntax"] == 1 and u["USE of another database"] == 0


def test_corroborated_decisions_need_two_paths(shop_report):
    adrs = {r["adr"] for r in shop_report["migration_map"]["corroborated_decisions"]}
    assert "0116-fixed-namespaces-community-edition-semantics" in adrs
    assert "0466-traversal-depth-admission-limit" in adrs
    # cited by a documentation section but never naming the error: must not be presented
    assert not any(a.startswith(("0058", "0482", "0520")) for a in adrs)


def test_files_ready(shop_report):
    assert [r["file"] for r in shop_report["migration_map"]["files_ready"]] == ["examples/shop_app/cypher/reports.cypher"]


def test_store_contains_project_graph(tmp_path):
    store = tmp_path / "p.rl"
    run_batch(["examples/shop_app"], store=str(store))
    db = relate.connect(str(store))
    counts = {r["label"]: r["n"] for r in db.execute("MATCH (n) RETURN labels(n)[0] AS label, count(*) AS n")}
    assert counts["File"] == 7 and counts["Query"] == 59 and counts["Blocker"] == 8
    path = list(db.execute("MATCH (f:File)-[:CONTAINS]->(:Query)-[:BLOCKED_BY]->(:Blocker)-[:DOCUMENTED_IN]->(:DocSection)-[:CITES]->(a:Adr) RETURN a.name AS a LIMIT 1"))
    assert path


# ---------- HTML report ----------
def test_html_is_self_contained_and_escapes_user_text(tmp_path):
    from relate_doctor.report_html import render_html
    f = tmp_path / "x.cypher"
    f.write_text("MATCH (n) WHERE n.t = '</script><img src=x onerror=alert(1)>' RETURN n;")
    html = render_html(run_batch([str(f)], store=str(tmp_path / "g.rl")))
    assert "</script><img" not in html and "\\u003c/script>" in html
    assert "http://" not in html.replace("http://www.w3.org/2000/svg", "") and "https://" not in html
    assert "default-src 'none'" in html and "/*__DATA__*/" not in html


def test_cli_writes_html(tmp_path, capsys):
    out = tmp_path / "r.html"
    f = tmp_path / "x.cypher"; f.write_text("MATCH (n) RETURN n;")
    assert main(["check", str(f), "--html", str(out)]) == 0
    assert out.read_text().startswith("<!doctype html>")
    capsys.readouterr()


# ---------- patterns found in real driver code (neo4j-examples/movies-python-bolt) ----------
def _py(tmp_path, code):
    f = tmp_path / "a.py"; f.write_text(textwrap.dedent(code))
    r = extract([str(f)])["found"]
    return [x.text.strip() for x in r if x.text], [x for x in r if not x.text]


def test_resolves_dedent_helper_wrapper(tmp_path):
    static, dyn = _py(tmp_path, '''
        from textwrap import dedent
        from typing import cast
        def query(q):
            return cast(str, dedent(q).strip())
        def f(driver):
            driver.execute_query(query("""
                MATCH (m:Movie) RETURN m
            """))
    ''')
    assert static == ["MATCH (m:Movie) RETURN m"] and not dyn


def test_resolves_single_assignment_variable_and_lambda(tmp_path):
    static, dyn = _py(tmp_path, """
        cypher_query = '''MATCH (n) RETURN n'''
        def f(session):
            return session.read_transaction(lambda tx: tx.run(cypher_query, a=1))
        def g(tx):
            q = "MATCH (a) " + "RETURN a"
            tx.run(q)
    """)
    assert sorted(static) == ["MATCH (a) RETURN a", "MATCH (n) RETURN n"] and not dyn


@pytest.mark.parametrize("code", [
    'def f(tx, l):\n    q = f"MATCH (n:{l}) RETURN n"\n    tx.run(q)\n',                    # f-string
    'def f(tx, q):\n    tx.run(q)\n',                                                         # parameter
    'def f(tx, x):\n    q = "MATCH (n) RETURN n"\n    if x:\n        q = "MATCH (m) RETURN m"\n    tx.run(q)\n',  # rebound
    'def f(tx, x):\n    q = "MATCH (n) "\n    q += x\n    tx.run(q)\n',                       # augmented
    'def build(a):\n    return "MATCH " + a\ndef f(tx):\n    tx.run(build("(n)"))\n',        # not a pass-through
    'q = "MATCH (n) RETURN n"\ndef f(tx, q):\n    tx.run(q)\n',                               # parameter shadows module name
])
def test_never_guesses_dynamic_queries(tmp_path, code):
    static, dyn = _py(tmp_path, code)
    assert static == [] and len(dyn) == 1


def test_server_and_process_run_calls_are_not_queries(tmp_path):
    static, dyn = _py(tmp_path, """
        import uvicorn, asyncio, subprocess
        def main(app, coro, cmd):
            uvicorn.run(app, port=1)
            asyncio.run(coro)
            subprocess.run(cmd)
    """)
    assert static == [] and dyn == []
