"""The migration patch: only verified rewrites, only literal places, proven on a copy, applies with git."""
import json, shutil, subprocess
from pathlib import Path
import pytest
from relate_doctor.cli import main
from relate_doctor.migrate import build_patch

OLD = "CREATE CONSTRAINT ON (u:User) ASSERT u.name IS UNIQUE"


def project(tmp_path, files):
    root = tmp_path / "project"
    for name, content in files.items():
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content.encode("utf-8"))
    return root


def apply(root, patch):
    git = shutil.which("git")
    if not git:
        pytest.skip("git is not installed")
    subprocess.run([git, "init", "-q"], cwd=root, check=True)
    subprocess.run([git, "config", "core.autocrlf", "false"], cwd=root, check=True)
    (root.parent / "p.patch").write_bytes(patch.encode("utf-8"))
    subprocess.run([git, "apply", str(root.parent / "p.patch")], cwd=root, check=True)


def test_patch_restores_the_guarantee_and_leaves_the_project_untouched(tmp_path):
    files = {"schema.cypher": OLD + ";\nCREATE CONSTRAINT ON (u:User) ASSERT exists(u.email);\n",
             "app.py": 'def f(session):\n    session.run("MERGE (u:User {name: $n, email: $e}) RETURN u")\n'
                       '    session.run("MATCH (n) WHERE exists(n.p) RETURN n")\n'}
    root = project(tmp_path, files)
    res = build_patch(root)
    assert (res["before"]["planning"]["REJECTED"], res["after"]["planning"]["REJECTED"]) == (3, 0)
    assert (res["before"]["lost_guarantees"], res["after"]["lost_guarantees"]) == (2, 0)
    assert res["files"] == ["app.py", "schema.cypher"] and res["manual"] == []
    assert {f: (root / f).read_text(encoding="utf-8") for f in files} == files      # untouched
    apply(root, res["patch"])
    assert "n.p IS NOT NULL" in (root / "app.py").read_text(encoding="utf-8")
    assert "REQUIRE n.name IS UNIQUE" in (root / "schema.cypher").read_text(encoding="utf-8")


@pytest.mark.parametrize("name,content", [
    ("s.cypher", OLD),                                                   # no final newline
    ("s.cypher", "// Схема\r\n" + OLD + ";\r\n"),                        # Windows line endings, non-ASCII
    ("q.json", json.dumps(["MATCH (n) WHERE exists(n.p)\nRETURN n"])),   # escaped inside JSON
])
def test_patch_applies_to_awkward_files(tmp_path, name, content):
    root = project(tmp_path, {name: content})
    res = build_patch(root)
    assert res["after"]["planning"]["REJECTED"] == 0
    apply(root, res["patch"])
    assert (root / name).read_bytes().count(b"\r\n") == content.count("\r\n")


def test_what_cannot_be_placed_is_listed_not_guessed(tmp_path):
    root = project(tmp_path, {"a.py": 'def f(s):\n    s.run("MATCH (n) WHERE " "exists(n.p) RETURN n")\n'})
    res = build_patch(root)
    assert res["patch"] == "" and res["manual"][0]["line"] == 2 and "IS NOT NULL" in res["manual"][0]["suggested"]


def test_cli_writes_the_patch(tmp_path, capsys):
    root = project(tmp_path, {"s.cypher": OLD + ";\n"})
    assert main(["fix", str(root), "--out", str(tmp_path / "m.patch")]) == 0
    assert (tmp_path / "m.patch").read_text(encoding="utf-8").startswith("diff --git a/s.cypher b/s.cypher")
    assert "rejected 1 -> 0" in capsys.readouterr().out


def test_demo_shop_patch_is_honest_about_what_remains():
    res = build_patch(Path(__file__).resolve().parent.parent / "examples" / "shop_app")
    assert (res["after"]["planning"]["REJECTED"], res["after"]["lost_guarantees"]) == (7, 0)
