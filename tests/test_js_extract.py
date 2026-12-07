"""JavaScript / TypeScript extraction: only provably static strings are planned."""
import pytest
from relate_doctor.extract import extract


def run(tmp_path, source, name="a.js"):
    (tmp_path / name).write_text(source, encoding="utf-8")
    return extract([str(tmp_path)])


def got(ex):
    return [(f.text, f.line, f.reason) for f in ex["found"]]


@pytest.mark.parametrize("name", ["a.js", "a.jsx", "a.mjs", "a.cjs", "a.ts", "a.mts", "a.cts", "a.tsx"])
def test_every_supported_extension(tmp_path, name):
    assert got(run(tmp_path, "session.run('MATCH (n) RETURN n')\n", name)) == [("MATCH (n) RETURN n", 1, None)]


def test_literals_constants_templates_and_escapes(tmp_path):
    src = """
const Q = `MATCH (m:Movie)
RETURN m`;
const A = "MATCH (a) " + 'RETURN a';
await session.run(Q);
await tx.run(A, {x: 1});
await driver.executeQuery("RETURN 'it\\'s' AS s");
"""
    assert [t for t, _, _ in got(run(tmp_path, src))] == [
        "MATCH (m:Movie)\nRETURN m", "MATCH (a) RETURN a", "RETURN 'it's' AS s"]


@pytest.mark.parametrize("source", [
    "s.run(`MATCH (n:${label}) RETURN n`)",
    "s.run('MATCH (n:' + label + ') RETURN n')",
    "s.run(query)",
    "let q = 'RETURN 1'; q = other; s.run(q)",
    "var q = 'RETURN 1'; s.run(q)",
    "const q = 'RETURN 1'; function f(q) { s.run(q) }",
    "{ const q = 'RETURN 1'; } s.run(q)",
    "const q = 'RETURN 1'; const f = ({q}) => s.run(q)",
    "s.run(cypher`MATCH (n) RETURN n`)",
    "s.run(build('x'))",
    "s.run(queries[0])",
    "s.run({text: q})",
    "s.run(...args)",
    "s.run('RETURN \\1')",
])
def test_anything_not_provably_static_needs_review(tmp_path, source):
    found = got(run(tmp_path, source))
    assert len(found) == 1 and found[0][0] is None and found[0][2].startswith("DYNAMIC_QUERY")


@pytest.mark.parametrize("source", [
    "// s.run('MATCH (n) DETACH DELETE n')",
    "/* s.run('MATCH (n) RETURN n') */",
    "const doc = \"s.run('MATCH (n) RETURN n')\";",
    "const re = /s.run\\('MATCH'\\)/;",
    "const t = `example: s.run('MATCH (n) RETURN n')`;",
    "const v = <p>s.run('MATCH (n) RETURN n')</p>;",
    "app.run(() => {}); session.executeRead(tx => tx)",
])
def test_text_that_is_not_a_query_call_is_ignored(tmp_path, source):
    assert got(run(tmp_path, source, "a.jsx")) == []


def test_same_name_in_different_functions_resolves_by_scope(tmp_path):
    src = """
function a(s) { const query = 'MATCH (a:A) RETURN a'; return s.run(query) }
function b(s) { const query = 'MATCH (b:B) RETURN b'; return s.run(query) }
const query = 'MATCH (c:C) RETURN c';
const c = (s) => s.run(query);
function d(s, query) { return s.run(query) }
function e(s) { let query = 'RETURN 1'; return s.run(query) }
"""
    assert [t for t, _, _ in got(run(tmp_path, src))] == [
        "MATCH (a:A) RETURN a", "MATCH (b:B) RETURN b", "MATCH (c:C) RETURN c", None, None]


def test_array_join_of_constants_is_static_but_not_of_variables(tmp_path):
    src = """
const a = ['MATCH (n)', 'RETURN n'].join('\\n');
s.run(a);
s.run(['MATCH (n)', where, 'RETURN n'].join(' '));
"""
    assert [t for t, _, _ in got(run(tmp_path, src))] == ["MATCH (n)\nRETURN n", None]


def test_unrelated_execute_and_query_calls_are_not_noise(tmp_path):
    assert got(run(tmp_path, "client.execute(obj); jq.query(sel); new Http().execute(a, b)")) == []
    found = got(run(tmp_path, "db.query(q); this.session.execute(q); store.run(q)"))
    assert [f[2] for f in found] == ["DYNAMIC_QUERY:identifier"] * 3
    assert got(run(tmp_path, "store.query('MATCH (n) RETURN n')"))[0][0] == "MATCH (n) RETURN n"


def test_sql_is_skipped_not_planned(tmp_path):
    ex = run(tmp_path, "db.query('SELECT * FROM t')")
    assert got(ex) == [] and ex["skipped_non_cypher"] == 1


def test_broken_file_is_reported_as_a_whole(tmp_path):
    found = got(run(tmp_path, "s.run('MATCH (n) RETURN n');\nfunction ( {{{\n"))
    assert len(found) == 1 and found[0][0] is None and found[0][2] == "JS_SYNTAX_ERROR"


def test_dependencies_and_build_output_are_not_scanned(tmp_path):
    for d in ("node_modules/x", "dist", "build"):
        (tmp_path / d).mkdir(parents=True)
        (tmp_path / d / "i.js").write_text("s.run('MATCH (n) RETURN n')")
    (tmp_path / "x.min.js").write_text("s.run('MATCH (n) RETURN n')")
    assert extract([str(tmp_path)])["files"] == 0


def test_missing_parser_is_never_silent(tmp_path, monkeypatch):
    from relate_doctor import js_extract

    def missing(_):
        raise ImportError
    monkeypatch.setattr(js_extract, "_parser", missing)
    assert got(run(tmp_path, "s.run('RETURN 1')")) == [(None, 1, "JS_PARSER_UNAVAILABLE")]
