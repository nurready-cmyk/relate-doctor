"""Split official Relate docs into sections and record which error kinds / ADRs each section names.

Every record keeps its source (file, heading, line, excerpt) so each graph edge is checkable.
Nothing is inferred: a section NAMES an error kind only if the kind string literally appears in it.
"""
from __future__ import annotations
import re
from pathlib import Path
from .adr_parser import _KIND

_HEAD = re.compile(r"^(#{1,4})\s+(.*\S)\s*$")
_ADR_REF = re.compile(r"ADR-(\d{4})")
_GQL = re.compile(r"\b\d{2}N\d{2}\b")
# docs write named errors as `Kind` next to a GQL code, e.g. (`ShortestPathCommonEndNodes`, 51N23)
_KIND_CODE = re.compile(r"`([A-Z][A-Za-z0-9]{5,})`[,\s(]*(?:\*\*)?(\d{2}N\d{2})|(\d{2}N\d{2})`?[:,\s(]*`([A-Z][A-Za-z0-9]{5,})`")
DOC_FILES = ["limitations.md", "reference/cypher-syntax.md", "reference/functions.md", "reference/python-library.md", "rust-api-spec.md"]


def parse_doc(path: Path, rel: str) -> list[dict]:
    lines = path.read_text(errors="replace").splitlines()
    sections, head, start, buf = [], rel, 1, []
    def flush():
        text = "\n".join(buf).strip()
        if text:
            kinds = sorted(set(_KIND.findall(text)) | {m[0] or m[3] for m in _KIND_CODE.findall(text)})
            sections.append({"file": rel, "heading": head, "line": start, "kinds": kinds, "codes": sorted(set(_GQL.findall(text))),
                             "adr_numbers": sorted(set(_ADR_REF.findall(text))), "text": text})
    in_code = False
    for i, ln in enumerate(lines, 1):
        if ln.startswith("```"):
            in_code = not in_code
        m = None if in_code else _HEAD.match(ln)
        if m:
            flush(); head, start, buf = m.group(2), i, []
        else:
            buf.append(ln)
    flush()
    return sections


def parse_all(docs_dir: Path) -> list[dict]:
    out = []
    for rel in DOC_FILES:
        p = docs_dir / rel
        if p.exists():
            out += parse_doc(p, rel)
    return out


def excerpt(section: dict, kind: str, width: int = 200) -> str:
    t = " ".join(section["text"].split())
    i = t.find(kind)
    a = max(0, i - width // 2)
    return t[a:a + width]
