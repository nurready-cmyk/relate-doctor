"""Packaging guards: files the product needs at runtime must be tracked by git.

Born from a real incident: relate_doctor/web/static/index.html was silently ignored
by the broad *.html rule and the UI served a crashed page from a clean checkout.
"""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

REQUIRED_TRACKED = [
    "relate_doctor/web/static/index.html",
    "relate_doctor/web/static/app.js",
    "relate_doctor/web/static/styles.css",
    "relate_doctor/report_template.html",
    "docs/demo/index.html",
    "docs/demo/data.js",
    "docs/demo/report.html",
    "store/relate_doctor.rl",
    "examples/shop_app/data/saved_queries.json",
]


def test_runtime_files_are_tracked():
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.splitlines()
    tracked = set(out)
    missing = [f for f in REQUIRED_TRACKED if f not in tracked]
    assert not missing, f"required runtime files not tracked by git: {missing}"


def test_no_required_file_is_gitignored():
    out = subprocess.run(["git", "check-ignore", "--stdin"], cwd=ROOT,
                         input="\n".join(REQUIRED_TRACKED), capture_output=True, text=True).stdout.splitlines()
    assert not out, f"required files match .gitignore: {out}"
