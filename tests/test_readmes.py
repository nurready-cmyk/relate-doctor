"""The three READMEs (en/es/ru) must carry identical numbers, commands and Cypher."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
READMES = [ROOT / "README.md", ROOT / "README.es.md", ROOT / "README.ru.md"]

PINNED = [
    "PLAN_BUILT 46 | REJECTED 10 | REVIEW_REQUIRED 3",
    "python -m relate_doctor check examples/shop_app",
    "python -m relate_doctor check examples/shop_app --html report.html --json --out report.json",
    "python -m relate_doctor serve-mcp",
    "python -m relate_doctor build-store",
    "relate-db==1.4.0",
    "674", "172", "277", "docs/race-proof.json",
    "CREATE CONSTRAINT order_id IF NOT EXISTS FOR (n:Order) REQUIRE n.id IS UNIQUE",
    "schema.cypher:4", "orders.py:6", "orders.py:17", "orders.py:30", "orders.py:51",
    "relate.Database(\"store/relate_doctor.rl\", read_only=True)",
    "**🇬🇧 [English](README.md) · 🇪🇸 [Español](README.es.md) · 🇷🇺 [Русский](README.ru.md)**",
    "Nurlan Dyussembayev",
]


def test_all_pinned_strings_present_in_every_readme():
    for path in READMES:
        text = path.read_text(encoding="utf-8")
        for s in PINNED:
            assert s in text, f"{path.name} missing: {s!r}"


def _cypher_blocks(text):
    return ["\n".join(l.strip() for l in b.splitlines() if l.strip())
            for b in re.findall(r"```cypher\n(.*?)```", text, re.S)]


def _bash_commands(text):
    return {l.strip() for b in re.findall(r"```bash\n(.*?)```", text, re.S)
            for l in b.splitlines() if l.strip() and not l.strip().startswith("#")}


def test_cypher_blocks_identical_across_readmes():
    blocks = [_cypher_blocks(p.read_text(encoding="utf-8")) for p in READMES]
    assert blocks[0] and blocks[0] == blocks[1] == blocks[2]


def test_bash_commands_identical_across_readmes():
    cmds = [_bash_commands(p.read_text(encoding="utf-8")) for p in READMES]
    assert cmds[0] and cmds[0] == cmds[1] == cmds[2]


def test_language_switcher_is_first_line():
    for path in READMES:
        first = path.read_text(encoding="utf-8").splitlines()[0]
        assert first.startswith("**🇬🇧") and first.endswith("**")


def test_no_self_assigned_scores():
    """Criteria fit is described, but we never assign ourselves points."""
    for path in READMES:
        assert not re.search(r"\b\d+\s*/\s*100\b", path.read_text(encoding="utf-8"))
