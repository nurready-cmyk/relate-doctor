"""relate-doctor CLI. Exit codes: 0 all plans built and coverage complete, 10 some REJECTED,
11 some REVIEW_REQUIRED or incomplete coverage (no supported files / no queries found; none rejected), 1 tool error."""
from __future__ import annotations
import argparse, json, sys
from .batch import run_batch
from .guarantees import describe
from .report_html import render_html
from .unprotected import describe as describe_key


def exit_code(rep: dict) -> int:
    p = rep["planning"]
    incomplete = rep.get("coverage", {}).get("state", "COMPLETE") != "COMPLETE"
    return 10 if p["REJECTED"] else 11 if (p["REVIEW_REQUIRED"] or incomplete) else 0


def render(rep: dict) -> str:
    e, p, f = rep["extraction"], rep["planning"], rep["fixes"]
    out = [f"relate-doctor  (Relate {rep['tool']['relate_version']})",
           f"Extraction : {e['files_scanned']} files, {e['static_found']} static queries ({e['unique_static']} unique), "
           f"{e['dynamic_unresolved']} dynamic unresolved, {e['non_cypher_skipped']} non-Cypher skipped",
           f"Planning   : PLAN_BUILT {p['PLAN_BUILT']} | REJECTED {p['REJECTED']} | REVIEW_REQUIRED {p['REVIEW_REQUIRED']}",
           f"Coverage   : {rep['coverage']['state']}" + ("" if rep["coverage"]["state"] == "COMPLETE" else f" — {rep['coverage']['note']}"),
           f"Unresolved : {rep['unresolved_dependencies'] or 'none'}",
           f"Fixes      : {f['proposed']} proposed, {f['verified_plan_built']} accepted by planner (behaviour not checked)", ""]
    m = rep["migration_map"]
    if m["top_blockers"]:
        out.append("Migration map (answered by Cypher over the project graph):")
        unblock = {r["blocker"]: r for r in m["files_unblocked_if_resolved"]}
        for r in m["top_blockers"]:
            u = unblock[r["blocker"]]
            out.append(f"   {r['queries']} queries / {r['files']} files  {r['blocker']}  "
                       f"(verified fixes: {r['with_verified_fix']}; files with no other rejection: {u['files_without_other_rejections']})")
        for r in m["corroborated_decisions"][:3]:
            out.append(f"   {r['adr']}: cited by the documenting section AND names the error ({r['queries']} queries: {', '.join(r['blockers'])})")
        out.append("")
    for r in m.get("hidden_risks", []):
        loc = r["rejected_declaration"]["locations"][0]
        out.append(f"[AT_RISK] hidden migration risk: uniqueness of {r['label']}.{r['property']} is not established")
        out.append(f"   rejected declaration: {loc['file']}" + (f":{loc['line']}" if loc["line"] else ""))
        for d in r["dependent_queries"]:
            dl = d["locations"][0]
            out.append(f"   depends on it ({d['how']}): {dl['file']}" + (f":{dl['line']}" if dl["line"] else ""))
        rem = r.get("remediation")
        if rem:
            out.append(f"   fix [{rem['verification']}]: {rem['fixed_constraint']}")
            proof = rem["engine_proof"]
            if proof.get("verified"):
                out.append(f"   engine proof: without constraint {proof['without_constraint']}; with constraint {proof['with_constraint']}")
        out.append("")
    for r in m.get("guarantee_risks", []):
        out.append(f"[AT_RISK] hidden migration risk: {describe(r)} is not established")
        out.append(f"   rejected declaration: {r['rejected_declaration']['file']}")
        for d in r["dependent_queries"]:
            out.append(f"   depends on it ({d['how']}): {d['file']}" + (f":{d['line']}" if d["line"] else ""))
        if r["remediation"]:
            out.append(f"   fix [{r['remediation']['verification']}]: {r['remediation']['fixed_constraint']}")
        out.append("")
    undeclared = m.get("unprotected_keys", [])
    if undeclared:
        out.append(f"[ADVICE] {len(undeclared)} get-or-create key(s) with no uniqueness constraint anywhere in the project")
        for r in undeclared[:10]:
            where = r["queries"][0]
            out.append(f"   {describe_key(r)}  MERGE in {where['file']}" + (f":{where['line']}" if where["line"] else "")
                       + (f" (+{len(r['queries']) - 1} more)" if len(r["queries"]) > 1 else ""))
            if r["suggestion"]:
                out.append(f"      declare [{r['suggestion']['verification']}]: {r['suggestion']['constraint']}")
        if len(undeclared) > 10:
            out.append(f"   ... and {len(undeclared) - 10} more (see --json)")
        out.append("")
    for r in m.get("hidden_risk_review_required", []):
        loc = r["locations"][0]
        out.append(f"[REVIEW_REQUIRED] {loc['file']}: {r['reason']}")
        out.append("")
    for it in rep["items"]:
        if it["status"] == "PLAN_BUILT" and not it["warnings"]:
            continue
        loc = ", ".join(f"{l['file']}:{l['line']}" if l["line"] else l["file"] for l in it["locations"][:2])
        out.append(f"[{it['status']}] {loc}")
        if it["query"]: out.append(f"   {it['query'][:100]}")
        if it["warnings"]: out.append(f"   warnings: {', '.join(it['warnings'])}")
        d = it["diagnosis"]
        if d and d.get("error_kind"):
            out.append(f"   {d['error_kind']} ({d['gql_status']}): {d['message'][:110]}")
            out.append(f"   related ADR ({d['evidence_level']}, cause not established)" + (f": {d['evidence'][0]['adr']}" if d["evidence"] else ": none found"))
        r = it["remediation"]
        if r: out.append(f"   fix [{r['verification']}]: {r['fixed_query'][:100]}")
    out.append("")
    out += ["Note: " + l for l in rep["limitations"][:2]]
    return "\n".join(out)


def utf8_output() -> None:
    """Windows consoles and pipes default to a legacy code page that cannot print queries or arrows."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def _fix(path: str, out: str) -> int:
    from .migrate import build_patch
    try:
        res = build_patch(path)
    except Exception as e:
        print(f"relate-doctor error: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    b, a = res["before"], res["after"]
    if not res["patch"]:
        print("Nothing to fix automatically: no planner-verified rewrite applies to this project.")
    else:
        with open(out, "w", encoding="utf-8", newline="") as fh:
            fh.write(res["patch"])
        print(f"Patch written to {out}: {len(res['applied'])} rewrites in {len(res['files'])} file(s). Your files are unchanged.")
        print(f"Re-checked on a temporary copy: rejected {b['planning']['REJECTED']} -> {a['planning']['REJECTED']}, "
              f"lost guarantees {b['lost_guarantees']} -> {a['lost_guarantees']}")
        print(f"Apply it inside the project folder: git apply {out}")
    for m in res["manual"]:
        print(f"  by hand: {m['file']}:{m['line']} — {m['reason']}")
    print(res["note"])
    return 0


def main(argv=None) -> int:
    utf8_output()
    ap = argparse.ArgumentParser(
        prog="relate-doctor",
        description="Find what breaks or silently stops being guaranteed when Cypher moves from Neo4j to Relate. "
                    "Queries are only planned with EXPLAIN, never executed.",
        epilog="Exit codes for check: 0 all plans built, 10 rejections present, "
               "11 reviews needed or incomplete coverage (never reported as clean), 1 tool error.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="assess Cypher queries against Relate")
    c.add_argument("paths", nargs="+", help="project folders or files to check")
    c.add_argument("--json", action="store_true", help="print the full report as JSON")
    c.add_argument("--out", help="write the JSON report to this file")
    c.add_argument("--html", help="write a self-contained HTML report to this file")
    c.add_argument("--timeout", type=int, default=120, help="seconds allowed for the planner (default 120)")
    c.add_argument("--store", help="Relate graph file to write (default .cache/relate_doctor.rl, not tracked by git)")
    bs = sub.add_parser("build-store", help="rebuild the knowledge graph file (default store/relate_doctor.rl)")
    bs.add_argument("--store", default=None, help="where to write the store")
    fx = sub.add_parser("fix", help="write a patch of planner-verified rewrites (your files are not modified)")
    fx.add_argument("path", help="project folder")
    fx.add_argument("--out", default="relate-migration.patch", help="patch file to write (default relate-migration.patch)")
    sub.add_parser("serve-mcp", help="MCP stdio server for AI agents (check_cypher, check_project_risks)")
    ui = sub.add_parser("ui", help="local web application (127.0.0.1 only)")
    ui.add_argument("--port", type=int, default=8620)
    a = ap.parse_args(argv)
    if a.cmd == "ui":
        from .web.server import main as ui_main
        ui_main(port=a.port)
        return 0
    if a.cmd == "serve-mcp":
        from .mcp_server import serve
        serve()
        return 0
    if a.cmd == "fix":
        return _fix(a.path, a.out)
    if a.cmd == "build-store":
        from pathlib import Path
        from .batch import CACHE, CHECKOUT, DEMO_DIR, ROOT
        from .graph import build
        target = a.store or str((ROOT / "store" if CHECKOUT else CACHE) / "relate_doctor.rl")
        import os
        from .batch import run_batch as _run
        os.chdir(ROOT)                      # keep stored file paths relative
        _run([DEMO_DIR.relative_to(ROOT).as_posix()], store=target)   # knowledge graph + demo project's migration map
        print(f"graph store written to {target} (knowledge graph + migration map of examples/shop_app)")
        return 0
    try:
        rep = run_batch(a.paths, timeout=a.timeout, store=a.store)
    except Exception as e:  # tool failure is distinct from findings
        print(f"relate-doctor error: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh: json.dump(rep, fh, indent=2, ensure_ascii=False)
    if a.html:
        with open(a.html, "w", encoding="utf-8") as fh: fh.write(render_html(rep))
    print(json.dumps(rep, indent=2, ensure_ascii=False) if a.json else render(rep))
    return exit_code(rep)


if __name__ == "__main__":
    sys.exit(main())
