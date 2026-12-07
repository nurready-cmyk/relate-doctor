"""The CI gate fails closed and points at the exact lines."""
from pathlib import Path
from relate_doctor import ci_gate

ROOT = Path(__file__).resolve().parent.parent


def test_demo_shop_is_blocked_with_annotations_and_summary(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(ROOT)
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    assert ci_gate.main(["examples/shop_app"]) == 1
    out = capsys.readouterr().out
    assert "::error file=examples/shop_app/cypher/schema.cypher,line=4,title=Hidden migration risk::" in out
    assert "| 46 | 10 | 3 | 1 |" in summary.read_text(encoding="utf-8")


def test_clean_project_passes_even_in_review_mode(monkeypatch):
    monkeypatch.chdir(ROOT)
    assert ci_gate.main(["--fail-on", "review", "examples/gate_pass"]) == 0


def test_nothing_checked_is_never_green(tmp_path):
    (tmp_path / "notes.txt").write_text("no queries here")
    assert ci_gate.main([str(tmp_path)]) == 1


def test_annotation_values_cannot_inject_workflow_commands():
    assert "\n" not in ci_gate._data("a\n::error::b") and ci_gate._prop("a,b:c") == "a%2Cb%3Ac"
