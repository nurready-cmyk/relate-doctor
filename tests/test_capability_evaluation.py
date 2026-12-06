"""The controlled capability evaluation must match its pre-recorded fixture outcomes."""
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent


def test_controlled_capability_evaluation_matches_recorded_expectations():
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    proc = subprocess.run(
        [sys.executable, "scripts/evaluate.py", "--json"],
        cwd=ROOT,
        env=env,
        text=True,
        capture_output=True,
        timeout=180,
    )
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout)
    assert len(result["cases"]) == 8
    assert result["all_expectations_met"] is True
    assert result["runtime_or_semantic_equivalence_proven"] is False
    assert all(case["expectations_met"] for case in result["cases"])
    query_statuses = {
        status
        for case in result["cases"]
        for status in case["actual"]["doctor_planning"]
        if case["actual"]["doctor_planning"][status]
    }
    assert query_statuses == {"PLAN_BUILT", "REJECTED", "REVIEW_REQUIRED"}
