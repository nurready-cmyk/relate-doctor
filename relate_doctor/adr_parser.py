"""Parse Relate ADR markdown files (frontmatter wikilinks) into plain records."""
from __future__ import annotations
import re
from pathlib import Path

_FM = re.compile(r"\A---\n(.*?)\n---\n?(.*)", re.S)
_LINK = re.compile(r"\[\[adr/([^\]|#]+)")
_KIND = re.compile(r"\b(?:[A-Z][A-Za-z0-9]*(?:Exceeded|NotFound|Mismatch|Conflict|Invalidity)|(?:Unsupported|Invalid|Unknown)[A-Z][A-Za-z0-9]*)\b")


def _scalar(fm: str, key: str):
    m = re.search(rf"^{key}:\s*(.+)$", fm, re.M)
    return m.group(1).strip().strip('"') if m else None


def _list(fm: str, key: str):
    m = re.search(rf"^{key}:\n((?:\s+-.*\n?)+)", fm + "\n", re.M)
    return [x.strip().lstrip("- ").strip().strip('"') for x in m.group(1).splitlines()] if m else []


_STOP = {"is", "the", "a", "of", "and", "to", "in", "for", "with", "adr"}


def _tokens_kind(kind: str) -> set[str]:
    return {t.lower() for t in re.findall(r"[A-Z][a-z0-9]+", kind)}


def _overlap(kind: str, name: str) -> int:
    words = {w for w in re.split(r"[-_]", re.sub(r"^\d+-", "", name)) if w not in _STOP}
    kt = _tokens_kind(kind)
    # treat "notfound" ~ "not"+"found" via plain token sets
    return len(kt & words)


def parse_adr(path: Path) -> dict | None:
    text = path.read_text(encoding="utf-8", errors="ignore")
    m = _FM.match(text)
    if not m:
        return None
    fm, body = m.groups()
    name = _scalar(fm, "name") or path.stem
    num = re.match(r"(\d+)", name)
    links = lambda key: [l for item in _list(fm, key) for l in _LINK.findall(item)]
    return {
        "name": name,
        "number": int(num.group(1)) if num else -1,
        "title": _scalar(fm, "title") or name,
        "status": _scalar(fm, "status") or "unknown",
        "area": _scalar(fm, "area") or "",
        "date": _scalar(fm, "date") or "",
        "references": links("REFERENCES"),
        "supersedes": links("SUPERSEDES"),
        "kinds": sorted(set(_KIND.findall(text))),
        "kind_counts": {k: len(re.findall(rf"\b{k}\b", text)) for k in set(_KIND.findall(text))},
        "kind_overlap": {k: _overlap(k, name) for k in set(_KIND.findall(text))},
        "path": str(path.name),
    }


def parse_dir(adr_dir: Path) -> list[dict]:
    out = [r for p in sorted(adr_dir.glob("*.md")) if (r := parse_adr(p))]
    return out
