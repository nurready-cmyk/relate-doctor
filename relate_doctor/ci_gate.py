"""Migration gate for CI (used by the GitHub Action in action.yml).

Fails the build on rejected queries, and also when nothing could be checked: an empty scan is
never a green build. Queries needing review fail only with --fail-on review.
"""
from __future__ import annotations
import argparse, os, sys, tempfile
from pathlib import Path
from .batch import run_batch
from .cli import utf8_output
from .guarantees import describe
from .unprotected import describe as describe_key


def _data(s: str) -> str:
    return s.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _prop(s: str) -> str:
    return _data(s).replace(":", "%3A").replace(",", "%2C")


def _where(loc: dict) -> str:
    out = f"file={_prop(loc['file'].split('#')[0])}"
    return out + (f",line={loc['line']}" if loc["line"] else "")


def verdict(rep: dict, fail_on: str) -> tuple[bool, str]:
    p = rep["planning"]
    partial = rep["coverage"]["state"] == "PARTIAL"
    unread = f"; {len(rep['coverage']['unread_files'])} file(s) were NOT checked" if partial else ""
    if rep["coverage"]["state"] not in ("COMPLETE", "PARTIAL"):
        return False, f"nothing was checked ({rep['coverage']['state']}): this is not a clean result"
    if not rep["extraction"]["static_found"]:       # only dynamic or unreadable: the planner saw nothing
        return False, "nothing was checked (no query text could be read): this is not a clean result" + unread
    if p["REJECTED"]:
        return False, f"{p['REJECTED']} rejected by the Relate planner" + unread
    if fail_on == "review" and p["REVIEW_REQUIRED"]:
        return False, f"{p['REVIEW_REQUIRED']} need manual review" + unread
    return True, "no rejected queries" + (f"; {p['REVIEW_REQUIRED']} still need manual review" if p["REVIEW_REQUIRED"] else "") + unread


def annotations(rep: dict) -> list[str]:
    out = []
    for r in rep["migration_map"]["hidden_risks"]:
        msg = (f"Uniqueness of {r['label']}.{r['property']} is not established: the declaration is rejected, "
               f"yet {len({d['qid'] for d in r['dependent_queries']})} passed queries use this key.")
        out.append(f"::error {_where(r['rejected_declaration']['locations'][0])},title=Hidden migration risk::{_data(msg)}")
    for r in rep["migration_map"]["guarantee_risks"]:
        d = r["rejected_declaration"]
        msg = f"{describe(r)} is not established: the declaration is rejected, yet passed queries rely on it."
        out.append(f"::error file={_prop(d['file'])},title=Hidden migration risk::{_data(msg)}")
    for it in rep["items"]:
        if it["status"] == "REJECTED":
            d = it["diagnosis"]
            for loc in it["locations"]:
                out.append(f"::error {_where(loc)},title=Rejected by Relate::{_data(d['error_kind'] + ': ' + d['message'][:200])}")
        elif it["status"] == "REVIEW_REQUIRED":
            for loc in it["locations"]:
                out.append(f"::warning {_where(loc)},title=Needs manual review::{_data(', '.join(it['warnings']) or 'not analysed')}")
    return out


def summary(rep: dict, ok: bool, why: str) -> str:
    p = rep["planning"]
    lines = [f"## Relate Doctor: {'passed' if ok else 'failed'}", "", why + ".", "",
             "| Plan built | Rejected | Needs review | Hidden risks |", "|---|---|---|---|",
             f"| {p['PLAN_BUILT']} | {p['REJECTED']} | {p['REVIEW_REQUIRED']} | {len(rep['migration_map']['hidden_risks']) + len(rep['migration_map']['guarantee_risks'])} |", ""]
    for r in rep["migration_map"]["hidden_risks"]:
        lines.append(f"- **Hidden risk:** `{r['label']}.{r['property']}` has no accepted uniqueness declaration, but queries use it as a key.")
    for r in rep["migration_map"]["guarantee_risks"]:
        lines.append(f"- **Hidden risk:** {describe(r)} is declared in a rejected form, but passed queries rely on it.")
    undeclared = rep["migration_map"]["unprotected_keys"]
    if undeclared:
        lines.append(f"- Advice: {len(undeclared)} get-or-create key(s) have no declared uniqueness constraint: "
                     + ", ".join(f"`{describe_key(r)}`" for r in undeclared[:10]) + ". This does not fail the gate.")
    lines += ["", "Plan built means the planner accepted the query. It does not prove the same results as on Neo4j."]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    utf8_output()
    ap = argparse.ArgumentParser(prog="relate_doctor.ci_gate")
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--fail-on", choices=("rejected", "review"), default="rejected")
    a = ap.parse_args(argv)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            rep = run_batch(a.paths, store=str(Path(tmp) / "gate.rl"))
    except Exception as e:
        print(f"::error title=Relate Doctor could not run::{_data(type(e).__name__ + ': ' + str(e))}")
        return 1
    ok, why = verdict(rep, a.fail_on)
    for line in annotations(rep):
        print(line)
    print(f"Relate Doctor: {why}")
    target = os.environ.get("GITHUB_STEP_SUMMARY")
    if target:
        with open(target, "a", encoding="utf-8") as fh:
            fh.write(summary(rep, ok, why))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
