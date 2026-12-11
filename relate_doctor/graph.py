"""Build the ADR knowledge graph inside a persistent Relate store."""
from __future__ import annotations
from pathlib import Path
import relate
from .adr_parser import parse_dir
from .docs_parser import parse_all, excerpt

DEFAULT_STORE = "data/relate_doctor.rl"


def build(adr_dir: Path, store: str = DEFAULT_STORE, docs_dir: Path | None = None):
    Path(store).parent.mkdir(parents=True, exist_ok=True)
    p = Path(store)
    if p.is_file():
        p.unlink()
    db = relate.connect(store)
    adrs = parse_dir(adr_dir)
    db.execute("CREATE CONSTRAINT adr_name IF NOT EXISTS FOR (a:Adr) REQUIRE a.name IS UNIQUE")
    db.execute(
        "UNWIND $rows AS r CREATE (:Adr {name:r.name, number:r.number, title:r.title, "
        "status:r.status, area:r.area, date:r.date})",
        {"rows": [{k: a[k] for k in ("name", "number", "title", "status", "area", "date")} for a in adrs]},
    )
    for rel, key in (("REFERENCES", "references"), ("SUPERSEDES", "supersedes")):
        pairs = [{"a": a["name"], "b": t} for a in adrs for t in a[key]]
        # relationship types cannot be query parameters: two static statements, never an interpolated name
        stmt = {"REFERENCES": "UNWIND $p AS x MATCH (a:Adr {name:x.a}), (b:Adr {name:x.b}) CREATE (a)-[:REFERENCES]->(b)",
                "SUPERSEDES": "UNWIND $p AS x MATCH (a:Adr {name:x.a}), (b:Adr {name:x.b}) CREATE (a)-[:SUPERSEDES]->(b)"}[rel]
        db.execute(stmt, {"p": pairs})
    docs = parse_all(docs_dir if docs_dir is not None else adr_dir.parent) if (docs_dir or (adr_dir.parent / "limitations.md").exists()) else []
    by_prefix = {a["name"].split("-")[0]: a["name"] for a in adrs}
    kinds = sorted({k for a in adrs for k in a["kinds"]} | {k for d in docs for k in d["kinds"]})
    db.execute("UNWIND $k AS n CREATE (:ErrorKind {name:n})", {"k": kinds})
    db.execute(
        "UNWIND $m AS x MATCH (a:Adr {name:x.a}), (e:ErrorKind {name:x.k}) CREATE (a)-[:MENTIONS {count:x.c, overlap:x.n}]->(e)",
        {"m": [{"a": a["name"], "k": k, "c": a["kind_counts"][k], "n": a["kind_overlap"][k]} for a in adrs for k in a["kinds"]]},
    )
    if docs:
        secs = [{"id": f'{d["file"]}#{d["line"]}', "file": d["file"], "heading": d["heading"], "line": d["line"], "codes": d["codes"],
                 "excerpt": " ".join(d["text"].split())[:240]} for d in docs]
        db.execute("UNWIND $s AS x CREATE (:DocSection {id:x.id, file:x.file, heading:x.heading, line:x.line, codes:x.codes, excerpt:x.excerpt})", {"s": secs})
        names = [{"id": f'{d["file"]}#{d["line"]}', "k": k, "x": excerpt(d, k)} for d in docs for k in d["kinds"]]
        db.execute("UNWIND $n AS x MATCH (d:DocSection {id:x.id}), (e:ErrorKind {name:x.k}) CREATE (d)-[:NAMES {excerpt:x.x}]->(e)", {"n": names})
        cites = [{"id": f'{d["file"]}#{d["line"]}', "a": by_prefix[n]} for d in docs for n in d["adr_numbers"] if n in by_prefix]
        db.execute("UNWIND $c AS x MATCH (d:DocSection {id:x.id}), (a:Adr {name:x.a}) CREATE (d)-[:CITES]->(a)", {"c": cites})
        # curated construct links: the section documents the rejected construct without naming the error kind
        nc = [{"id": f'{d["file"]}#{d["line"]}', "k": c["kind"], "lit": c["literal"], "x": c["excerpt"]}
              for d in docs for c in d["constructs"]]
        if nc:
            db.execute("UNWIND $n AS x MERGE (:ErrorKind {name:x.k})", {"n": nc})
            db.execute("UNWIND $n AS x MATCH (d:DocSection {id:x.id}), (e:ErrorKind {name:x.k}) "
                       "CREATE (d)-[:NAMES_CONSTRUCT {literal:x.lit, excerpt:x.x}]->(e)", {"n": nc})
    return db
