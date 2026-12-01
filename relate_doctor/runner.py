"""Run a Cypher statement on a real (in-memory) Relate engine and classify the outcome."""
from __future__ import annotations
import re
import relate

_KIND = re.compile(r"(?:error:\s+(?:parse error:\s+)?|^)([A-Z][A-Za-z0-9]+):")


def seed(db):
    db.execute("CREATE (:Person {id:1, name:'Ann'})-[:KNOWS]->(:Person {id:2, name:'Bob'})")


def run(query: str) -> dict:
    """Execute in a fresh in-memory database; never touches user data."""
    db = relate.connect(":memory:")
    seed(db)
    try:
        rows = list(db.execute(query))
        return {"status": "OK", "rows": len(rows), "kind": None, "message": None}
    except Exception as e:  # engine errors are the signal we want to capture
        msg = " ".join(str(e).split())
        m = _KIND.search(msg)
        kind = m.group(1) if m else ("ParseError" if "parse error" in msg else type(e).__name__)
        return {"status": "ERROR", "rows": 0, "kind": kind, "message": msg[:300], "exc": type(e).__name__}
