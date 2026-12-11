"""Directory-scan bounds: an oversized tree, file or total read volume is REPORTED with a
SCAN_LIMIT reason (coverage turns PARTIAL), never silently skipped and never read into memory."""
import relate_doctor.extract as extract_mod
from relate_doctor.extract import extract
from relate_doctor.batch import UNREAD


def test_too_many_files_is_reported_not_scanned(tmp_path, monkeypatch):
    monkeypatch.setattr(extract_mod, "MAX_SCAN_FILES", 2)
    for i in range(5):
        (tmp_path / f"q{i}.cypher").write_text(f"MATCH (n{i}) RETURN n{i}", encoding="utf-8")
    ex = extract([str(tmp_path)])
    markers = [f for f in ex["found"] if f.reason and f.reason.startswith("SCAN_LIMIT:FILES")]
    assert markers and "SCAN_LIMIT" in UNREAD
    assert sum(1 for f in ex["found"] if f.text) == 2   # only the first two files were read


def test_oversize_file_is_reported_not_read(tmp_path, monkeypatch):
    monkeypatch.setattr(extract_mod, "MAX_SCAN_FILE_BYTES", 16)
    (tmp_path / "big.cypher").write_text("MATCH (n) RETURN n; " * 100, encoding="utf-8")
    ex = extract([str(tmp_path)])
    assert any(f.reason == "SCAN_LIMIT:FILE_BYTES" for f in ex["found"])
    assert not any(f.text for f in ex["found"])         # the file was never read into memory


def test_total_byte_budget_stops_the_scan(tmp_path, monkeypatch):
    monkeypatch.setattr(extract_mod, "MAX_SCAN_TOTAL_BYTES", 40)
    for i in range(4):
        (tmp_path / f"q{i}.cypher").write_text("MATCH (n) RETURN n; ", encoding="utf-8")   # 20 bytes each
    ex = extract([str(tmp_path)])
    assert any(f.reason and f.reason.startswith("SCAN_LIMIT:TOTAL_BYTES") for f in ex["found"])
    assert sum(1 for f in ex["found"] if f.text) <= 2


def test_normal_projects_stay_under_the_default_limits(tmp_path):
    for i in range(3):
        (tmp_path / f"q{i}.cypher").write_text(f"MATCH (n{i}) RETURN n{i}", encoding="utf-8")
    ex = extract([str(tmp_path)])
    assert not any(f.reason and f.reason.startswith("SCAN_LIMIT") for f in ex["found"])
    assert sum(1 for f in ex["found"] if f.text) == 3
