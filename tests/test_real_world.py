"""Committed real-world evidence is always validated; network reproduction is opt-in."""
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "real_world_scan.py"


def run_script(*args):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=ROOT,
        text=True,
        capture_output=True,
        timeout=900,
    )


def test_saved_real_world_reports_are_internally_consistent():
    proc = run_script("--check-saved")
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.count("saved evidence valid") == 4


def test_real_world_reports_match_local_checkouts():
    checkout_root = os.environ.get("RELATE_DOCTOR_REAL_WORLD_CHECKOUTS")
    if not checkout_root:
        pytest.skip("set RELATE_DOCTOR_REAL_WORLD_CHECKOUTS to rerun pinned public repositories")
    root = Path(checkout_root)
    missing = [name for name in ("movies-python-bolt", "health-graph", "networkx-neo4j") if not (root / name / ".git").exists()]
    if missing:
        pytest.skip(f"local real-world checkouts missing: {', '.join(missing)}")
    proc = run_script("--check", "--checkout-root", str(root))
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.count("fresh scan matches saved evidence") == 4
