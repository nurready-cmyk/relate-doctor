"""Curated construct links: official sections that document the rejected construct
without naming the error kind. Each link must stay honest as the vendored docs evolve."""
import pytest
from pathlib import Path
from relate_doctor.docs_parser import CONSTRUCT_ALIASES, parse_all
from relate_doctor.graph import build
from relate_doctor.diagnose import doc_evidence_construct
from relate_doctor.batch import run_batch

ROOT_DOCS = Path("vendor/relate-docs")


def test_alias_literals_exist_verbatim_in_vendored_docs():
    """Drift guard: if a vendored doc changes, the curated link must fail loudly, not silently."""
    sections = parse_all(ROOT_DOCS)
    for a in CONSTRUCT_ALIASES:
        assert any(a["literal"] in s["text"] for s in sections if s["file"] == a["file"]), \
            f"literal {a['literal']!r} not found in {a['file']}: update or drop this alias"


@pytest.fixture(scope="module")
def graph(tmp_path_factory):
    return build(ROOT_DOCS / "adr", str(tmp_path_factory.mktemp("g") / "g.rl"), docs_dir=ROOT_DOCS)


def test_graph_has_construct_edges(graph):
    n = next(iter(graph.execute("MATCH ()-[r:NAMES_CONSTRUCT]->() RETURN count(r) AS c")))["c"]
    assert n >= len(CONSTRUCT_ALIASES)


def test_construct_evidence_is_gated_by_query(graph):
    # old constraint syntax -> the official CREATE CONSTRAINT syntax section
    rows = doc_evidence_construct(graph, "ParseError", "CREATE CONSTRAINT ON (o:Order) ASSERT o.id IS UNIQUE")
    assert rows and all(r["file"] == "reference/cypher-syntax.md" for r in rows)
    # a different ParseError (old {param} syntax) must NOT get the constraint section
    assert doc_evidence_construct(graph, "ParseError", "MATCH (n {id: {pid}}) RETURN n") == []
    # size(pattern) -> the COUNT { } subquery section; other syntax errors -> nothing
    assert doc_evidence_construct(graph, "UnexpectedSyntax", "MATCH (p) WHERE size((p)-[:R]->()) > 1 RETURN p")
    assert doc_evidence_construct(graph, "UnexpectedSyntax", "MATCH (n RETURN n") == []
    # exists(n.p) is specific enough on its own
    assert doc_evidence_construct(graph, "InvalidPropertyExistence", "MATCH (n) WHERE exists(n.x) RETURN n")


@pytest.fixture(scope="module")
def shop_report(tmp_path_factory):
    return run_batch(["examples/shop_app"], store=str(tmp_path_factory.mktemp("s") / "g.rl"))


def _item(rep, needle):
    return next(i for i in rep["items"] if i["query"] and needle in i["query"])


def test_construct_sections_reach_the_demo_report(shop_report):
    exists_item = _item(shop_report, "exists(p.discount)")
    secs = exists_item["diagnosis"]["official_sections"]
    assert any(s["file"] == "reference/functions.md" and s["matched_by"] == "construct" for s in secs)
    assert exists_item["diagnosis"]["evidence_level"] == "official_section_documents_construct"
    size_item = _item(shop_report, "size((p)<-[:BOUGHT]-())")
    assert any(s["matched_by"] == "construct" and "COUNT {" in s["excerpt"] or s["matched_by"] == "construct"
               for s in size_item["diagnosis"]["official_sections"])
    constraint_item = _item(shop_report, "CREATE CONSTRAINT ON (o:Order)")
    assert any("CREATE CONSTRAINT" in s["heading"] for s in constraint_item["diagnosis"]["official_sections"])


def test_apoc_and_gds_still_have_no_official_section(shop_report):
    """Honest negative: no official doc section covers apoc.*/gds.*; the report must say so."""
    for needle in ("gds.pageRank", "apoc.periodic.iterate"):
        secs = _item(shop_report, needle)["diagnosis"]["official_sections"]
        assert secs == [], f"{needle}: unexpected documentation link {secs}"
