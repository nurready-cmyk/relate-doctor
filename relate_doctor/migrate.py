"""Turn the planner-verified rewrites into one patch, and prove it on a temporary copy.

Nothing in the project is modified. A rewrite is used only if the planner accepted it, only where the
original text sits literally in the file, and the result is re-checked by the same pipeline. Whatever
could not be applied is listed, never dropped. A built plan still does not prove the same results.
"""
from __future__ import annotations
import difflib, json, shutil, tempfile
from pathlib import Path

from .batch import run_batch
from .explain_gate import PLAN_BUILT, REJECTED


def rewrites(report: dict) -> dict:
    """item id -> replacement text, planner-verified only."""
    out = {it["id"]: it["remediation"]["fixed_query"] for it in report["items"]
           if it["status"] == REJECTED and it["remediation"] and it["remediation"]["verification"] == PLAN_BUILT}
    m = report["migration_map"]
    # declarations behind a lost guarantee: also the forms no query rewrite covers (exists(), node keys, ...)
    for r in m["hidden_risks"] + m["guarantee_risks"]:
        fix = r.get("remediation")
        if fix and fix["verification"] == PLAN_BUILT:
            out[r["rejected_declaration"]["qid"]] = fix["fixed_constraint"]
    return out


def _offset(text: str, line: int | None) -> int:
    start = 0
    for _ in range((line or 1) - 1):
        start = text.find("\n", start) + 1
        if not start:
            return 0
    return start


def _replace(text: str, old: str, new: str, line: int | None, is_json: bool) -> str | None:
    """Replace the occurrence that starts at or after the reported line; None if it is not literally there."""
    forms = [(old, new), (old.replace("\n", "\r\n"), new.replace("\n", "\r\n"))]
    if is_json:
        forms += [(json.dumps(old, ensure_ascii=a)[1:-1], json.dumps(new, ensure_ascii=a)[1:-1]) for a in (True, False)]
    for a, b in forms:
        at = text.find(a, _offset(text, line))
        if at >= 0:
            return text[:at] + b + text[at + len(a):]
    return None


def _diff(name: str, old: str, new: str) -> str:
    """Unified diff that `git apply` accepts, including files without a final newline."""
    lines = difflib.unified_diff(old.splitlines(True), new.splitlines(True), "a/" + name, "b/" + name)
    body = "".join(l if l.endswith("\n") else l + "\n\\ No newline at end of file\n" for l in lines)
    return f"diff --git a/{name} b/{name}\n{body}" if body else ""


def _summary(report: dict) -> dict:
    m = report["migration_map"]
    return {"planning": report["planning"], "lost_guarantees": len(m["hidden_risks"]) + len(m["guarantee_risks"])}


def build_patch(project: str | Path, report: dict | None = None) -> dict:
    root = Path(project).resolve()
    base = root if root.is_dir() else root.parent
    if report is None:
        with tempfile.TemporaryDirectory() as tmp:
            report = run_batch([str(root)], store=str(Path(tmp) / "before.rl"))
    wanted = rewrites(report)
    texts: dict[str, list[str]] = {}          # relative name -> [original, patched]
    applied, manual = [], []
    for it in report["items"]:
        if it["id"] not in wanted:
            continue
        # later lines first, so an earlier replacement never shifts a position still to be used
        for loc in sorted(it["locations"], key=lambda l: (l["file"], -(l["line"] or 0))):
            where = {"file": loc["file"].split("#")[0], "line": loc["line"]}
            path = _locate(where["file"], base)
            if path is None:
                manual.append({**where, "reason": "file not found in the project"})
                continue
            name = path.relative_to(base).as_posix()
            if name not in texts:
                try:
                    original = path.read_bytes().decode("utf-8")
                except UnicodeDecodeError:
                    manual.append({**where, "reason": "file is not UTF-8"})
                    continue
                texts[name] = [original, original]
            patched = _replace(texts[name][1], it["query"], wanted[it["id"]], loc["line"], name.endswith(".json"))
            if patched is None:
                manual.append({"file": name, "line": loc["line"], "reason": "the query is assembled from parts or escaped",
                               "suggested": wanted[it["id"]]})
            else:
                texts[name][1] = patched
                applied.append({"file": name, "line": loc["line"], "old": it["query"], "new": wanted[it["id"]]})
    changed = {name: pair for name, pair in sorted(texts.items()) if pair[0] != pair[1]}
    after = _recheck(root, base, changed) if changed else report
    return {
        "patch": "".join(_diff(name, *pair) for name, pair in changed.items()),
        "files": list(changed),
        "applied": sorted(applied, key=lambda a: (a["file"], a["line"] or 0)),
        "manual": manual,
        "before": _summary(report),
        "after": _summary(after),
        "note": "Re-checked on a temporary copy. A built plan does not prove the same results as on Neo4j.",
    }


def _locate(reported: str, base: Path) -> Path | None:
    """Report paths are relative to the working directory or to the project."""
    for candidate in (Path(reported), base / reported):
        if candidate.is_file() and candidate.resolve().is_relative_to(base):
            return candidate.resolve()
    return None


def _recheck(root: Path, base: Path, changed: dict) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "copy"
        if root.is_dir():
            shutil.copytree(root, copy, symlinks=True, ignore=shutil.ignore_patterns(".git", "node_modules", ".venv"))
        else:
            copy.mkdir()
            shutil.copy2(root, copy / root.name)
        for name, (_, new) in changed.items():
            (copy / name).write_bytes(new.encode("utf-8"))
        return run_batch([str(copy if root.is_dir() else copy / root.name)], store=str(Path(tmp) / "after.rl"))
