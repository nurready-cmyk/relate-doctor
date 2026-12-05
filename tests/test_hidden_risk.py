"""Hidden migration risk: rejected uniqueness declaration vs queries that pass and use the key."""
import json
import pytest
import relate
from relate_doctor import hidden_risk
from relate_doctor.hidden_risk import analyze, find_key_usages, parse_constraint, is_unsupported_constraint, \
    prove_constraint_effect, suggest_fixed_constraint, AT_RISK
from relate_doctor.batch import run_batch
from relate_doctor.migration_graph import RISK_QUERY


# ---------- engine facts (pinned on relate-db 1.4.0, in-memory database) ----------
def test_old_constraint_syntax_rejected():
    with pytest.raises(Exception) as e:
        relate.Database(":memory:").execute("CREATE CONSTRAINT ON (o:Order) ASSERT o.id IS UNIQUE")
    assert getattr(e.value, "gql_status", None) == "42N06" and "expected FOR" in str(e.value)


def test_new_constraint_syntax_accepted_and_visible():
    db = relate.Database(":memory:")
    db.execute("CREATE CONSTRAINT order_id IF NOT EXISTS FOR (o:Order) REQUIRE o.id IS UNIQUE")
    rows = db.execute("SHOW CONSTRAINTS").data
    assert any(r["name"] == "order_id" and r["type"] == "NODE_PROPERTY_UNIQUENESS" for r in rows)


def test_merge_twice_without_constraint_keeps_one_node():
    db = relate.Database(":memory:")
    db.execute("MERGE (o:Order {id:1})")
    db.execute("MERGE (o:Order {id:1})")
    assert db.execute("MATCH (o:Order) RETURN count(o) AS c").data[0]["c"] == 1


def test_create_duplicate_without_constraint_makes_two_nodes():
    db = relate.Database(":memory:")
    db.execute("MERGE (o:Order {id:1})")
    db.execute("CREATE (:Order {id:1})")
    assert db.execute("MATCH (o:Order {id:1}) RETURN count(o) AS c").data[0]["c"] == 2


def test_second_create_with_constraint_rejected():
    db = relate.Database(":memory:")
    db.execute("CREATE CONSTRAINT order_id IF NOT EXISTS FOR (o:Order) REQUIRE o.id IS UNIQUE")
    db.execute("CREATE (:Order {id:1})")
    with pytest.raises(Exception) as e:
        db.execute("CREATE (:Order {id:1})")
    assert (getattr(e.value, "kind", None) or type(e.value).__name__) == "ConstraintVerificationFailed"


# ---------- declaration parsing ----------
def test_parse_old_and_new_declarations():
    assert parse_constraint("CREATE CONSTRAINT ON (o:Order) ASSERT o.id IS UNIQUE") == \
        {"label": "Order", "property": "id", "syntax": "neo4j_4x"}
    assert parse_constraint("CREATE CONSTRAINT order_id IF NOT EXISTS FOR (o:Order) REQUIRE o.id IS UNIQUE") == \
        {"label": "Order", "property": "id", "syntax": "cypher25"}
    assert parse_constraint("CREATE CONSTRAINT FOR (o:Order) REQUIRE o.id IS UNIQUE")["label"] == "Order"


def test_unsupported_constraint_forms_are_not_parsed():
    composite = "CREATE CONSTRAINT FOR (o:Order) REQUIRE (o.a, o.b) IS UNIQUE"
    assert parse_constraint(composite) is None and is_unsupported_constraint(composite)
    existence = "CREATE CONSTRAINT FOR (o:Order) REQUIRE o.id IS NOT NULL"
    assert parse_constraint(existence) is None and is_unsupported_constraint(existence)
    assert not is_unsupported_constraint("MATCH (n) RETURN n")


# ---------- key usage extraction ----------
def test_usages_from_node_patterns_all_clauses():
    q = ("MATCH (o:Order {id: $id}) CREATE (o2:Order {id: $id2}) "
         "MERGE (o3:Order {id: $id3}) RETURN o")
    usages, _ = find_key_usages(q)
    hows = sorted(u["how"] for u in usages if u["property"] == "id")
    assert hows == ["CREATE", "MATCH", "MERGE"]


def test_anonymous_node_pattern_counts():
    usages, _ = find_key_usages("MATCH (:Order {id: $id}) RETURN 1")
    assert usages == [{"label": "Order", "property": "id", "how": "MATCH"}]


def test_usages_from_where_and_set_only_when_bound():
    usages, _ = find_key_usages("MATCH (o:Order) WHERE o.status = 'NEW' SET o.flag = true RETURN o")
    assert {(u["property"], u["how"]) for u in usages} == {("status", "WHERE"), ("flag", "SET")}


def test_return_and_order_by_properties_are_not_usages():
    usages, _ = find_key_usages("MATCH (o:Order) RETURN o.id AS i ORDER BY o.created")
    assert usages == []


def test_unbound_variables_are_never_guessed():
    usages, _ = find_key_usages("LOAD CSV FROM 'file:///x' AS row MERGE (o:Order {id: row.id}) SET o.note = row.note")
    assert ({"label": "Order", "property": "id", "how": "MERGE"} in usages)
    assert all(u["property"] != "note" or u["how"] == "SET" for u in usages)  # row.* never attributed to Order


def test_comments_and_string_literals_do_not_trigger():
    q = ("// MATCH (c:Customer {code: 1}) RETURN c\n"
         "MATCH (o:Order) /* MERGE (o:Order {id: 9}) */ SET o.note = 'Customer {code: 2}' RETURN o")
    usages, _ = find_key_usages(q)
    assert not any(u["label"] == "Customer" for u in usages)
    assert not any(u["property"] == "code" for u in usages)


def test_label_alone_is_not_a_usage():
    usages, _ = find_key_usages("MATCH (o:Order)-[:CONTAINS]->(p) RETURN o.id")
    assert usages == []


# ---------- risk analysis (synthetic items) ----------
def _item(qid, text, status, file="f.cypher", line=1):
    return {"id": qid, "query": text, "status": status, "locations": [{"file": file, "line": line}]}


def test_accepted_twin_protects_property():
    items = [_item(1, "CREATE CONSTRAINT ON (o:Order) ASSERT o.id IS UNIQUE", "REJECTED"),
             _item(2, "CREATE CONSTRAINT order_id IF NOT EXISTS FOR (o:Order) REQUIRE o.id IS UNIQUE", "PLAN_BUILT"),
             _item(3, "MATCH (o:Order {id: $id}) RETURN o", "PLAN_BUILT")]
    assert analyze(items)["risks"] == []


def test_rejected_declaration_without_dependents_is_not_a_hidden_risk():
    items = [_item(1, "CREATE CONSTRAINT ON (o:Order) ASSERT o.id IS UNIQUE", "REJECTED"),
             _item(2, "MATCH (o:Order) RETURN o", "PLAN_BUILT")]
    assert analyze(items)["risks"] == []


def test_same_label_different_property_is_not_a_risk():
    items = [_item(1, "CREATE CONSTRAINT ON (o:Order) ASSERT o.id IS UNIQUE", "REJECTED"),
             _item(2, "MATCH (o:Order {status: $s}) RETURN o", "PLAN_BUILT")]
    assert analyze(items)["risks"] == []


def test_rejected_dependent_query_does_not_create_risk():
    items = [_item(1, "CREATE CONSTRAINT ON (o:Order) ASSERT o.id IS UNIQUE", "REJECTED"),
             _item(2, "MATCH (o:Order {id: $id}) WHERE exists(o.x) RETURN o", "REJECTED")]
    assert analyze(items)["risks"] == []


def test_unsupported_constraint_goes_to_review_required():
    items = [_item(1, "CREATE CONSTRAINT FOR (o:Order) REQUIRE (o.a, o.b) IS UNIQUE", "REJECTED")]
    a = analyze(items)
    assert a["risks"] == [] and len(a["review_required"]) == 1


def test_risk_disappears_after_fix_applied_to_copy():
    items = [_item(1, "CREATE CONSTRAINT ON (o:Order) ASSERT o.id IS UNIQUE", "REJECTED"),
             _item(2, "MERGE (o:Order {id: $id}) RETURN o", "PLAN_BUILT")]
    assert len(analyze(items)["risks"]) == 1
    fixed_items = [_item(1, suggest_fixed_constraint("Order", "id"), "PLAN_BUILT"),
                   _item(2, "MERGE (o:Order {id: $id}) RETURN o", "PLAN_BUILT")]
    assert analyze(fixed_items)["risks"] == []


# ---------- remediation proof (empty in-memory database, generated statements only) ----------
def test_prove_constraint_effect():
    proof = prove_constraint_effect("Order", "id")
    assert proof["verified"] and "2 nodes" in proof["without_constraint"]
    assert "ConstraintVerificationFailed" in proof["with_constraint"]


def test_suggest_fixed_constraint_validates_identifiers():
    with pytest.raises(ValueError):
        suggest_fixed_constraint("Order; DETACH DELETE n", "id")


# ---------- end to end on the demo project (pinned) ----------
@pytest.fixture(scope="module")
def shop_report(tmp_path_factory):
    return run_batch(["examples/shop_app"], store=str(tmp_path_factory.mktemp("s") / "g.rl"))


def test_shop_app_exactly_one_hidden_risk(shop_report):
    risks = shop_report["migration_map"]["hidden_risks"]
    assert len(risks) == 1 and (risks[0]["label"], risks[0]["property"]) == ("Order", "id")
    assert risks[0]["risk"] == AT_RISK


def test_shop_app_risk_dependents(shop_report):
    risk = shop_report["migration_map"]["hidden_risks"][0]
    deps = risk["dependent_queries"]
    assert len(deps) == 4
    assert sorted(d["how"] for d in deps) == ["CREATE", "MATCH", "MATCH", "MERGE"]
    assert all(d["locations"][0]["file"] == "examples/shop_app/app/orders.py" for d in deps)
    decl = risk["rejected_declaration"]
    assert decl["syntax"] == "neo4j_4x" and decl["locations"][0]["file"] == "examples/shop_app/cypher/schema.cypher"


def test_shop_app_no_risk_for_accepted_constraints(shop_report):
    keys = {(r["label"], r["property"]) for r in shop_report["migration_map"]["hidden_risks"]}
    assert ("User", "id") not in keys and ("Product", "sku") not in keys


def test_shop_app_risk_remediation_is_planner_and_engine_verified(shop_report):
    rem = shop_report["migration_map"]["hidden_risks"][0]["remediation"]
    assert rem["verification"] == "PLAN_BUILT" and rem["semantic_equivalence"] == "NOT_CHECKED"
    assert "FOR (n:Order) REQUIRE n.id IS UNIQUE" in rem["fixed_constraint"]
    assert rem["engine_proof"]["verified"]


def test_graph_itself_answers_the_risk_query(shop_report):
    rows = shop_report["migration_map"]["hidden_risk_paths"]
    assert len(rows) == 4
    assert {r["p.label"] for r in rows} == {"Order"} and {r["p.name"] for r in rows} == {"id"}
    assert sorted(r["u.how"] for r in rows) == ["CREATE", "MATCH", "MATCH", "MERGE"]
    assert shop_report["migration_map"]["hidden_risk_query"] == RISK_QUERY


def test_report_with_risks_is_json_serializable(shop_report):
    json.dumps(shop_report)
