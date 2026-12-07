"""Small exploratory run: agent-style queries through the check_cypher path.

Honesty framing (also written into the generated doc):
- the 45 queries were written by us to mimic what an AI agent produces for Relate;
- this is NOT a benchmark and proves nothing about any model or about real projects;
- PLAN_BUILT means the planner accepted the query, not that results are correct;
- fixes are planner-verified rewrites; behaviour preservation is not checked.

Regenerate: python scripts/run_agent_eval.py  (writes docs/agent-eval.md)
"""
from __future__ import annotations
import json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from relate_doctor.batch import gate_many  # noqa: E402
from relate_doctor.fixes import suggest  # noqa: E402


def main() -> None:
    queries = json.loads((ROOT / "docs" / "agent-eval" / "queries.json").read_text(encoding="utf-8"))
    texts = [q["q"] for q in queries]
    first = gate_many(texts, 120)
    rows, rejected, fixed_ok = [], 0, 0
    for q, text, res in zip(queries, texts, first):
        status = res["status"]
        fix_status = "—"
        if status == "REJECTED":
            rejected += 1
            kind = res["error"]["kind"] if res["error"] else None
            fx = suggest(text, kind, lambda t: gate_many([t], 30)[0]["status"]) if kind else None
            if fx:
                fix_status = fx["verification"]
                fixed_ok += fx["verification"] == "PLAN_BUILT"
            else:
                fix_status = "no rewrite rule"
        rows.append((q["id"], q["task"], status, fix_status))
    out = ["# Agent-style query check — exploratory run",
           "",
           "**What this is not:** not a benchmark, not proof of anything about any model or real project. "
           "The 45 queries were written by us to mimic what an AI agent produces for Relate. "
           "`PLAN_BUILT` means the planner accepted the query, not that results are correct. "
           "Fixes are planner-verified rewrites; behaviour preservation is not checked.",
           "",
           f"Totals on relate-db 1.4.0: {len(queries)} queries → first pass PLAN_BUILT {len(queries) - rejected - sum(1 for r in rows if r[2] == 'REVIEW_REQUIRED')} / REJECTED {rejected} / REVIEW_REQUIRED {sum(1 for r in rows if r[2] == 'REVIEW_REQUIRED')}; "
           f"of the {rejected} rejected, {fixed_ok} pass planning after one verified rewrite.",
           "",
           "| id | task | first check | after verified rewrite |", "|---|---|---|---|"]
    for r in rows:
        out.append("| " + " | ".join(r) + " |")
    out.append("")
    (ROOT / "docs" / "agent-eval.md").write_text("\n".join(out), encoding="utf-8")
    print("\n".join(out[:8]))


if __name__ == "__main__":
    main()
