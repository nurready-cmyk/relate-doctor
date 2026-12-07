#!/usr/bin/env python3
"""Run the controlled capability evaluation.

The fixtures are deliberately constructed and their expected outcomes are committed
before execution. This is not a benchmark and does not estimate real-world accuracy.
User queries are sent only through EXPLAIN. The independent baseline deliberately does
not import Relate Doctor's extractor or planner gate.
"""
from __future__ import annotations

import argparse
import importlib.metadata
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
FIXTURES = ROOT / "tests" / "fixtures" / "capability_eval"
MANIFEST = FIXTURES / "manifest.json"
SOURCE_SUFFIXES = {".py", ".json", ".cypher", ".cql", ".js", ".mjs", ".cjs", ".ts", ".tsx"}
VALID_QUERY_STATUSES = {"PLAN_BUILT", "REJECTED", "REVIEW_REQUIRED"}

# A fixed, published list. It intentionally scans raw text, including comments and
# strings, just as a simple grep-based check would.
GREP_PATTERNS = {
    "legacy_property_exists": re.compile(r"\bexists\s*\(\s*[A-Za-z_]\w*\s*\.\s*[A-Za-z_]\w*\s*\)", re.I),
    "legacy_constraint_syntax": re.compile(r"\bCREATE\s+CONSTRAINT\s+ON\b[^;]*\bASSERT\b", re.I | re.S),
    "apoc_procedure": re.compile(r"\bapoc\.[A-Za-z_]\w*", re.I),
    "gds_procedure": re.compile(r"\bgds\.[A-Za-z_]\w*", re.I),
    "leading_profile": re.compile(r"^\s*PROFILE\b", re.I | re.M),
}
_LEADING_MODE = re.compile(r"^\s*(EXPLAIN|PROFILE)\b", re.I)


def load_manifest() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def grep_scan(project: Path) -> dict:
    hits = []
    for path in sorted(p for p in project.rglob("*") if p.is_file() and p.suffix.lower() in SOURCE_SUFFIXES):
        text = path.read_text(encoding="utf-8", errors="replace")
        for pattern_id, pattern in GREP_PATTERNS.items():
            for match in pattern.finditer(text):
                line = text.count("\n", 0, match.start()) + 1
                excerpt = text.splitlines()[line - 1].strip()[:160] if text.splitlines() else ""
                hits.append({
                    "pattern": pattern_id,
                    "file": path.relative_to(project).as_posix(),
                    "line": line,
                    "excerpt": excerpt,
                })
    hits.sort(key=lambda h: (h["file"], h["line"], h["pattern"]))
    return {"patterns": sorted({h["pattern"] for h in hits}), "hits": hits}


def _explain_one(query: str) -> dict:
    """Independent baseline: one controlled EXPLAIN call, never a raw user query."""
    import relate

    body = query.strip().rstrip(";")
    mode = _LEADING_MODE.match(body)
    if mode and mode.group(1).upper() == "PROFILE":
        return {"status": "REVIEW_REQUIRED", "error_kind": None, "warning": "PROFILE_EXECUTES"}
    if mode:
        body = body[mode.end():].lstrip()
    try:
        db = relate.Database(":memory:")
        db.execute("EXPLAIN " + body)
        return {"status": "PLAN_BUILT", "error_kind": None, "warning": None}
    except Exception as exc:
        return {
            "status": "REJECTED",
            "error_kind": getattr(exc, "kind", None) or type(exc).__name__,
            "warning": None,
        }


def independent_explain(queries: list[str], timeout: int = 15) -> dict:
    if not queries:
        return {"applicable": False, "reason": "NO_EXACT_STATIC_QUERY", "results": []}
    results = []
    for query in queries:
        try:
            proc = subprocess.run(
                [sys.executable, str(Path(__file__).resolve()), "--explain-one"],
                input=query,
                text=True,
                encoding="utf-8",
                capture_output=True,
                timeout=timeout,
                cwd=ROOT,
            )
            if proc.returncode != 0:
                raise RuntimeError(proc.stderr[-300:])
            result = json.loads(proc.stdout)
            if result.get("status") not in VALID_QUERY_STATUSES:
                raise ValueError("invalid child status")
        except (subprocess.TimeoutExpired, RuntimeError, ValueError, json.JSONDecodeError) as exc:
            result = {
                "status": "REVIEW_REQUIRED",
                "error_kind": None,
                "warning": f"BASELINE_UNAVAILABLE:{type(exc).__name__}",
            }
        results.append(result)
    return {"applicable": True, "reason": None, "results": results}


def doctor_scan(project: Path) -> dict:
    from relate_doctor.batch import run_batch

    with tempfile.TemporaryDirectory(prefix="relate-doctor-eval-") as tmp:
        report = run_batch([str(project)], store=str(Path(tmp) / "evaluation.rl"))
    return {
        "coverage": report["coverage"]["state"],
        "extraction": report["extraction"],
        "planning": report["planning"],
        "items": [
            {
                "status": item["status"],
                "warnings": item["warnings"],
                "error_kind": item["error"]["kind"] if item["error"] else None,
            }
            for item in report["items"]
        ],
        "hidden_risks": [
            {
                "label": risk["label"],
                "property": risk["property"],
                "dependent_queries": len(risk["dependent_queries"]),
            }
            for risk in report["migration_map"]["hidden_risks"]
        ],
    }


def _actual_summary(grep: dict, explain: dict, doctor: dict) -> dict:
    return {
        "grep_patterns": grep["patterns"],
        "explain_applicable": explain["applicable"],
        "explain_statuses": [r["status"] for r in explain["results"]],
        "doctor_coverage": doctor["coverage"],
        "doctor_planning": doctor["planning"],
        "doctor_hidden_risks": len(doctor["hidden_risks"]),
        "doctor_dynamic_unresolved": doctor["extraction"]["dynamic_unresolved"],
    }


def evaluate_case(case: dict) -> dict:
    project = FIXTURES / case["project"]
    grep = grep_scan(project)
    explain = independent_explain(case["oracle_queries"])
    doctor = doctor_scan(project)
    actual = _actual_summary(grep, explain, doctor)
    expected = case["expected"]
    mismatches = [
        {"field": key, "expected": expected[key], "actual": actual.get(key)}
        for key in expected
        if actual.get(key) != expected[key]
    ]
    return {
        "id": case["id"],
        "description": case["description"],
        "expected": expected,
        "actual": actual,
        "grep": grep,
        "independent_explain": explain,
        "relate_doctor": doctor,
        "expectations_met": not mismatches,
        "mismatches": mismatches,
    }


def evaluate_all() -> dict:
    manifest = load_manifest()
    cases = [evaluate_case(case) for case in manifest["cases"]]
    return {
        "schema_version": manifest["schema_version"],
        "name": manifest["name"],
        "scope": manifest["scope"],
        "environment": {
            "python": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
            "relate_db": importlib.metadata.version("relate-db"),
        },
        "runtime_or_semantic_equivalence_proven": manifest["runtime_or_semantic_equivalence_proven"],
        "grep_pattern_ids": sorted(GREP_PATTERNS),
        "cases": cases,
        "all_expectations_met": all(case["expectations_met"] for case in cases),
    }


def format_table(result: dict) -> str:
    lines = [
        f"{result['name']} (relate-db {result['environment']['relate_db']})",
        "",
        "case | grep | independent EXPLAIN | Relate Doctor | hidden risks | expected",
        "--- | --- | --- | --- | --- | ---",
    ]
    for case in result["cases"]:
        grep = ", ".join(case["actual"]["grep_patterns"]) or "no pattern"
        explain = ", ".join(case["actual"]["explain_statuses"]) or "not applicable"
        planning = case["actual"]["doctor_planning"]
        doctor = ", ".join(f"{key}={planning[key]}" for key in ("PLAN_BUILT", "REJECTED", "REVIEW_REQUIRED") if planning[key])
        lines.append(
            f"{case['id']} | {grep} | {explain} | {doctor or 'no query result'} | "
            f"{case['actual']['doctor_hidden_risks']} | {'yes' if case['expectations_met'] else 'NO'}"
        )
    lines += [
        "",
        "Runtime or semantic equivalence proven by any method: no.",
        f"All pre-recorded expectations met: {'yes' if result['all_expectations_met'] else 'NO'}",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the controlled capability evaluation")
    parser.add_argument("--json", action="store_true", help="print the full result as JSON")
    parser.add_argument("--check", action="store_true", help="return non-zero if a pre-recorded expectation differs")
    parser.add_argument("--output", type=Path, help="also write the full JSON result to this path")
    parser.add_argument("--explain-one", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    if args.explain_one:
        print(json.dumps(_explain_one(sys.stdin.read())))
        return 0

    result = evaluate_all()
    rendered = json.dumps(result, indent=2, ensure_ascii=False)
    if args.output:
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered if args.json else format_table(result))
    return 1 if args.check and not result["all_expectations_met"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
