#!/usr/bin/env python3
"""Reproduce planner-only scans of pinned public Neo4j repositories.

The target checkout is never imported or executed. Python is parsed as text/AST and
extracted Cypher is sent only through Relate EXPLAIN. Saved evidence contains hashes,
locations and planner facts, not copied query source text.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
DEFAULT_MANIFEST = ROOT / "docs" / "real-world.json"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
SUPPORTED_SUFFIXES = {".py", ".json", ".cypher", ".cql", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".mts", ".cts", ".tsx"}
VALID_COVERAGE = {"COMPLETE", "PARTIAL", "NO_SUPPORTED_FILES", "NO_QUERIES_FOUND"}
VALID_STATUSES = {"PLAN_BUILT", "REJECTED", "REVIEW_REQUIRED"}


def canonical(value: dict) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def load_manifest(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema_version") != 1 or data.get("relate_version") != "1.4.0":
        raise ValueError("manifest must pin schema_version 1 and relate-db 1.4.0")
    repos = data.get("repositories")
    if not isinstance(repos, list) or not 1 <= len(repos) <= 5:
        raise ValueError("manifest must contain one to five repositories")
    ids, reports = set(), set()
    for repo in repos:
        rid = repo.get("id", "")
        if not ID_RE.fullmatch(rid) or rid in ids:
            raise ValueError(f"invalid or duplicate repository id: {rid!r}")
        ids.add(rid)
        if not SHA_RE.fullmatch(repo.get("commit_sha", "")):
            raise ValueError(f"{rid}: commit_sha must be a full lowercase SHA")
        if not repo.get("url", "").startswith("https://github.com/") or not repo["url"].endswith(".git"):
            raise ValueError(f"{rid}: only an HTTPS GitHub clone URL is allowed")
        scan_paths = repo.get("scan_paths")
        if not isinstance(scan_paths, list) or not scan_paths:
            raise ValueError(f"{rid}: scan_paths must be non-empty")
        for raw in scan_paths:
            path_part = PurePosixPath(raw)
            if path_part.is_absolute() or ".." in path_part.parts:
                raise ValueError(f"{rid}: unsafe scan path {raw!r}")
        report = PurePosixPath(repo.get("saved_report", ""))
        if report.is_absolute() or ".." in report.parts or report.parts[:2] != ("docs", "real-world"):
            raise ValueError(f"{rid}: saved_report must be under docs/real-world/")
        if str(report) in reports:
            raise ValueError(f"duplicate saved_report: {report}")
        reports.add(str(report))
    return data


def select_repositories(manifest: dict, selected: list[str] | None) -> list[dict]:
    repos = manifest["repositories"]
    if not selected:
        return repos
    by_id = {repo["id"]: repo for repo in repos}
    unknown = sorted(set(selected) - set(by_id))
    if unknown:
        raise ValueError(f"unknown project ids: {', '.join(unknown)}")
    return [by_id[rid] for rid in selected]


def run(command: list[str], cwd: Path | None = None) -> str:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    proc = subprocess.run(command, cwd=cwd, env=env, text=True, encoding="utf-8", errors="replace", capture_output=True, timeout=300)
    if proc.returncode != 0:
        raise RuntimeError(f"command failed ({proc.returncode}): {' '.join(command)}\n{proc.stderr[-500:]}")
    return proc.stdout.strip()


def verify_checkout(checkout: Path, repo: dict, require_clean: bool) -> None:
    if not (checkout / ".git").exists():
        raise ValueError(f"{repo['id']}: checkout has no .git directory")
    head = run(["git", "rev-parse", "HEAD"], checkout)
    if head != repo["commit_sha"]:
        raise ValueError(f"{repo['id']}: expected {repo['commit_sha']}, got {head}")
    if require_clean and run(["git", "status", "--porcelain", "--untracked-files=all"], checkout):
        raise ValueError(f"{repo['id']}: local checkout is not clean")
    root = checkout.resolve()
    for raw in repo["scan_paths"]:
        target = (checkout / raw).resolve()
        if target != root and root not in target.parents:
            raise ValueError(f"{repo['id']}: scan path escapes checkout: {raw}")
        if not target.exists():
            raise ValueError(f"{repo['id']}: scan path does not exist: {raw}")
        candidates = [target] if target.is_file() else target.rglob("*")
        for candidate in candidates:
            if candidate.is_symlink() and candidate.suffix.lower() in SUPPORTED_SUFFIXES:
                raise ValueError(f"{repo['id']}: supported source is a symlink: {candidate.relative_to(checkout)}")


def clone_exact(repo: dict, parent: Path) -> Path:
    checkout = parent / repo["id"]
    run(["git", "init", str(checkout)])
    run(["git", "remote", "add", "origin", repo["url"]], checkout)
    run(["git", "fetch", "--depth=1", "--no-tags", "origin", repo["commit_sha"]], checkout)
    run(["git", "checkout", "--detach", "FETCH_HEAD"], checkout)
    verify_checkout(checkout, repo, require_clean=True)
    return checkout


@contextlib.contextmanager
def working_directory(path: Path):
    before = Path.cwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(before)


def relative_location(location: dict) -> dict:
    file_name = location["file"]
    base, marker, fragment = file_name.partition("#")
    path = PurePosixPath(base)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError(f"non-relative source path in report: {file_name}")
    return {"file": base + (marker + fragment if marker else ""), "line": location.get("line")}


def compact_report(report: dict, repo: dict) -> dict:
    items = []
    for item in report["items"]:
        query = item["query"]
        items.append({
            "id": item["id"],
            "query_sha256": hashlib.sha256(query.encode("utf-8")).hexdigest() if query is not None else None,
            "locations": [relative_location(loc) for loc in item["locations"]],
            "status": item["status"],
            "warnings": item["warnings"],
            "error": ({
                "kind": item["error"].get("kind"),
                "gql_status": item["error"].get("gql_status"),
                "stage": item["error"].get("stage"),
            } if item["error"] else None),
            "review_reason": ((item.get("diagnosis") or {}).get("reason") if item["status"] == "REVIEW_REQUIRED" else None),
            "remediation_verification": ((item.get("remediation") or {}).get("verification")),
        })
    risks = []
    for risk in report["migration_map"]["hidden_risks"]:
        risks.append({
            "label": risk["label"],
            "property": risk["property"],
            "rejected_declaration": {
                "qid": risk["rejected_declaration"]["qid"],
                "locations": [relative_location(loc) for loc in risk["rejected_declaration"]["locations"]],
            },
            "dependent_queries": [
                {
                    "qid": dep["qid"],
                    "how": dep["how"],
                    "locations": [relative_location(loc) for loc in dep["locations"]],
                }
                for dep in risk["dependent_queries"]
            ],
            "remediation_verification": ((risk.get("remediation") or {}).get("verification")),
        })
    reviews = [
        {
            "qid": review.get("qid"),
            "locations": [relative_location(loc) for loc in review["locations"]],
            "reason": review["reason"],
        }
        for review in report["migration_map"]["hidden_risk_review_required"]
    ]
    guarantee_risks = report["migration_map"]["guarantee_risks"]   # ids, files, lines only: no query text
    return {
        "schema_version": 1,
        "source": {
            "id": repo["id"],
            "url": repo["url"],
            "commit_sha": repo["commit_sha"],
            "scan_paths": repo["scan_paths"],
        },
        "tool": report["tool"],
        "summary": {
            "extraction": report["extraction"],
            "coverage": report["coverage"]["state"],
            "planning": report["planning"],
            "fixes": report["fixes"],
            "unresolved_dependencies": report["unresolved_dependencies"],
            "hidden_risks": len(risks),
            "hidden_risk_review_required": len(reviews),
            "guarantee_risks": len(guarantee_risks),
        },
        "items": items,
        "hidden_risks": risks,
        "hidden_risk_review_required": reviews,
        "guarantee_risks": guarantee_risks,
        "limitations": report["limitations"],
    }


def scan_checkout(checkout: Path, repo: dict, temp_root: Path) -> dict:
    verify_checkout(checkout, repo, require_clean=True)
    from relate_doctor.batch import run_batch

    with working_directory(checkout):
        report = run_batch(repo["scan_paths"], store=str(temp_root / f"{repo['id']}.rl"), timeout=300)
    verify_checkout(checkout, repo, require_clean=True)
    evidence = compact_report(report, repo)
    unavailable = [
        item["id"] for item in evidence["items"]
        if any(warning in {"GATE_UNAVAILABLE", "GATE_ERROR", "TIMEOUT"} for warning in item["warnings"])
    ]
    if unavailable:
        raise RuntimeError(f"{repo['id']}: planner gate unavailable for items {unavailable}")
    validate_evidence(evidence, repo)
    return evidence


def expected_summary(repo: dict) -> dict:
    return repo["expected"]


def validate_evidence(evidence: dict, repo: dict) -> None:
    expected_source = {
        "id": repo["id"],
        "url": repo["url"],
        "commit_sha": repo["commit_sha"],
        "scan_paths": repo["scan_paths"],
    }
    if evidence.get("schema_version") != 1 or evidence.get("source") != expected_source:
        raise ValueError(f"{repo['id']}: saved source identity mismatch")
    if evidence.get("tool", {}).get("relate_version") != "1.4.0":
        raise ValueError(f"{repo['id']}: report did not use relate-db 1.4.0")
    summary = evidence.get("summary", {})
    comparable = {key: summary.get(key) for key in expected_summary(repo)}
    if comparable != expected_summary(repo):
        raise ValueError(f"{repo['id']}: summary differs from manifest\nexpected={expected_summary(repo)}\nactual={comparable}")
    if summary.get("coverage") not in VALID_COVERAGE:
        raise ValueError(f"{repo['id']}: invalid coverage state")
    items = evidence.get("items", [])
    if [item.get("id") for item in items] != list(range(1, len(items) + 1)):
        raise ValueError(f"{repo['id']}: item ids are not sequential")
    counts = {status: 0 for status in VALID_STATUSES}
    static = dynamic = 0
    for item in items:
        status = item.get("status")
        if status not in VALID_STATUSES:
            raise ValueError(f"{repo['id']}: invalid query status {status!r}")
        counts[status] += 1
        static += item.get("query_sha256") is not None
        dynamic += item.get("query_sha256") is None
        if "query" in item:
            raise ValueError(f"{repo['id']}: foreign query source must not be committed")
        for location in item.get("locations", []):
            relative_location(location)
    if counts != summary.get("planning"):
        raise ValueError(f"{repo['id']}: planning counts do not match items")
    if static != summary["extraction"]["unique_static"] or dynamic != summary["extraction"]["dynamic_unresolved"]:
        raise ValueError(f"{repo['id']}: extraction counts do not match items")
    if len(evidence.get("hidden_risks", [])) != summary.get("hidden_risks"):
        raise ValueError(f"{repo['id']}: hidden-risk count mismatch")
    if len(evidence.get("hidden_risk_review_required", [])) != summary.get("hidden_risk_review_required"):
        raise ValueError(f"{repo['id']}: hidden-risk review count mismatch")


def saved_path(repo: dict) -> Path:
    path = (ROOT / repo["saved_report"]).resolve()
    docs_root = (ROOT / "docs" / "real-world").resolve()
    if docs_root not in path.parents:
        raise ValueError(f"{repo['id']}: saved report escapes docs/real-world")
    return path


def load_saved(repo: dict) -> dict:
    path = saved_path(repo)
    raw = path.read_text(encoding="utf-8")
    data = json.loads(raw)
    validate_evidence(data, repo)
    if raw != canonical(data):
        raise ValueError(f"{repo['id']}: saved JSON is not canonical")
    return data


def print_summary(repo: dict, evidence: dict, action: str) -> None:
    summary = evidence["summary"]
    print(
        f"{repo['id']}: {action}; commit={repo['commit_sha']}; relate={evidence['tool']['relate_version']}; "
        f"coverage={summary['coverage']}; planning={summary['planning']}; "
        f"hidden_risks={summary['hidden_risks']}"
    )


def with_temporary_checkouts(repos: list[dict], callback) -> None:
    with tempfile.TemporaryDirectory(prefix="relate-doctor-real-world-") as tmp:
        temp_root = Path(tmp).resolve()
        if temp_root == ROOT or ROOT in temp_root.parents:
            raise RuntimeError("temporary checkout root must be outside the project")
        for repo in repos:
            checkout = clone_exact(repo, temp_root)
            callback(repo, checkout, temp_root)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Record or verify pinned public-repository scans")
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--record", action="store_true", help="clone exact SHAs and write canonical saved reports")
    modes.add_argument("--check", action="store_true", help="re-run scans and compare with saved reports")
    modes.add_argument("--check-saved", action="store_true", help="validate committed evidence without network or Relate")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--project", action="append", help="repository id; repeat to select more than one")
    parser.add_argument("--checkout-root", type=Path, help="use clean local checkouts ROOT/<id> with --check")
    args = parser.parse_args(argv)

    try:
        manifest = load_manifest(args.manifest.resolve())
        repos = select_repositories(manifest, args.project)
        if args.checkout_root and not args.check:
            raise ValueError("--checkout-root is allowed only with --check")

        if args.check_saved:
            for repo in repos:
                evidence = load_saved(repo)
                print_summary(repo, evidence, "saved evidence valid")
            return 0

        def process(repo: dict, checkout: Path, temp_root: Path) -> None:
            evidence = scan_checkout(checkout, repo, temp_root)
            if args.record:
                path = saved_path(repo)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(canonical(evidence), encoding="utf-8")
                print_summary(repo, evidence, "recorded")
            else:
                saved = load_saved(repo)
                if evidence != saved:
                    raise ValueError(f"{repo['id']}: fresh report differs from saved evidence")
                print_summary(repo, evidence, "fresh scan matches saved evidence")

        if args.checkout_root:
            with tempfile.TemporaryDirectory(prefix="relate-doctor-real-world-store-") as tmp:
                temp_root = Path(tmp).resolve()
                if temp_root == ROOT or ROOT in temp_root.parents:
                    raise RuntimeError("temporary store root must be outside the project")
                for repo in repos:
                    process(repo, args.checkout_root.resolve() / repo["id"], temp_root)
        else:
            with_temporary_checkouts(repos, process)
        return 0
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError, subprocess.TimeoutExpired) as exc:
        print(f"real-world scan error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
