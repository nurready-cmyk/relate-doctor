import relate
import json
from pathlib import Path
import pytest
from relate_doctor.graph import build
from relate_doctor.runner import run
from relate_doctor.diagnose import verdict, evidence, baseline_evidence
from relate_doctor.adr_parser import parse_dir
from relate_doctor.fixes import suggest

ADR = Path("vendor/relate-docs/adr")


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    return build(ADR, str(tmp_path_factory.mktemp("g") / "t.rl"))


def test_graph_counts(db):
    n = next(iter(db.execute("MATCH (a:Adr) RETURN count(a) AS n")))["n"]
    assert n == 674


def test_valid_query_passes(db):
    assert verdict(db, run("MATCH (n) RETURN count(n) AS c"))["verdict"] == "PASS"


def test_id_function_is_not_flagged(db):
    # looks suspicious to a linter, but actually runs on Relate
    assert verdict(db, run("MATCH (n) RETURN id(n)"))["verdict"] == "PASS"


def test_traversal_depth_fail_with_adr(db):
    v = verdict(db, run("MATCH p=(a)-[*1..5000]->(b) RETURN p"))
    assert v["verdict"] == "FAIL" and v["confidence"] == "HIGH"
    assert v["evidence"][0]["mentioned_in"].startswith("0466")


def test_unknown_namespace_picks_relevant_adr(db):
    v = verdict(db, run("USE analytics MATCH (n) RETURN n"))
    assert v["evidence"][0]["mentioned_in"].startswith("0146")


def test_environment_dependent_is_needs_review(db):
    assert verdict(db, run("CALL db.index.vector.queryNodes('x', 3, [0.1])"))["verdict"] == "NEEDS REVIEW"


def _gate(t):
    from relate_doctor.explain_gate import check
    return check(t)["status"]


def test_fix_is_planner_verified():
    q = "MATCH (p:Person) WHERE exists(p.name) RETURN p"
    kind = run(q)["kind"]
    fx = suggest(q, kind, _gate)
    assert fx and fx["verification"] == "PLAN_BUILT" and fx["semantic_equivalence"] == "NOT_CHECKED"


def test_no_fix_when_no_rule():
    q = "CALL apoc.create.node(['A'], {}) YIELD node RETURN node"
    assert suggest(q, run(q)["kind"], _gate) is None


def test_graph_matches_plain_python_baseline(db):
    adrs = parse_dir(ADR)
    for kind in ("DatabaseNotFound", "ProcedureNotFound", "TraversalDepthExceeded"):
        g = {(e["mentioned_in"], e["governing"], e["hops"]) for e in evidence(db, kind)}
        b = {(e["mentioned_in"], e["governing"], e["hops"]) for e in baseline_evidence(adrs, kind)}
        assert g == b


def test_run_is_isolated():
    run("CREATE (:Leak)")
    assert next(iter(__import__("relate").connect(":memory:").execute("MATCH (n:Leak) RETURN count(n) AS c")))["c"] == 0


def test_reproducible():
    q = "MATCH p=(a)-[*1..5000]->(b) RETURN p"
    assert run(q) == run(q)


# ---------- Stage 1: pin the Python API contract on the installed version ----------
def test_python_api_contract_explain_returns_plan_and_notifications():
    db = relate.Database(":memory:")
    r = db.execute("EXPLAIN RETURN $foo")
    assert type(r).__name__ == "QueryResult"
    assert r.plan["schema"] == "relate.plan/v1" and r.plan["root"]["operator"]
    assert any(n["gql_status"] == "01N60" for n in r.notifications)
    assert r.query_type and r.elapsed_ms >= 0


def test_python_api_contract_connection_consume_summary():
    s = relate.connect(":memory:").execute("EXPLAIN RETURN $foo").consume()
    assert type(s).__name__ == "ResultSummary" and s.plan and s.notifications


def test_engine_error_fields_available():
    try:
        relate.Database(":memory:").execute("EXPLAIN MATCH (n) WHERE exists(n.x) RETURN n")
    except Exception as e:
        assert e.gql_status == "42N06" and e.stage == "compile" and e.retryable is False
    else:
        raise AssertionError("expected rejection")
