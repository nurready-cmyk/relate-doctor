"""Extract Cypher statements with file/line from .cypher/.cql, .json and .py files.

Only STATIC strings are extracted. Anything built dynamically (f-strings, concatenation,
variables) is reported as an unresolved DYNAMIC_QUERY - its content is never guessed.
"""
from __future__ import annotations
import ast, json, re
from dataclasses import dataclass
from pathlib import Path

_CYPHER_START = re.compile(
    r"^\s*(?://[^\n]*\n\s*)*(MATCH|OPTIONAL|CREATE|MERGE|CALL|RETURN|UNWIND|WITH|SHOW|LOAD|DROP|FOREACH|USE|EXPLAIN|PROFILE|CYPHER|SET|REMOVE|DELETE|DETACH|FINISH)\b",
    re.I)
_EXEC_ATTRS = {"execute", "run", "query", "execute_query", "executemany", "read_transaction", "write_transaction"}


@dataclass
class Found:
    text: str | None          # None => dynamic/unresolved
    file: str
    line: int | None
    source: str               # cypher | json | python
    reason: str | None = None  # why unresolved


def looks_like_cypher(s: str) -> bool:
    return bool(_CYPHER_START.match(s))


def _split_statements(src: str):
    """Yield (statement, first_line) splitting on ';' outside strings/comments/backticks."""
    stmts, buf, line, start_line = [], [], 1, None
    i, n, quote = 0, len(src), None
    while i < n:
        c = src[i]
        if quote:
            buf.append(c)
            if c == "\\" and i + 1 < n:
                buf.append(src[i + 1]); i += 1
            elif c == quote:
                quote = None
            if c == "\n": line += 1
        elif c in "'\"`":
            quote = c; buf.append(c)
            if start_line is None: start_line = line
        elif src.startswith("//", i):
            j = src.find("\n", i); j = n if j == -1 else j
            i = j; continue
        elif src.startswith("/*", i):
            j = src.find("*/", i + 2); j = n if j == -1 else j + 2
            line += src.count("\n", i, j); i = j; continue
        elif c == ";":
            text = "".join(buf).strip()
            if text: stmts.append((text, start_line or line))
            buf, start_line = [], None
        else:
            if not c.isspace() and start_line is None: start_line = line
            buf.append(c)
            if c == "\n": line += 1
        i += 1
    text = "".join(buf).strip()
    if text: stmts.append((text, start_line or line))
    return stmts


def from_cypher(path: Path) -> list[Found]:
    return [Found(t, str(path), ln, "cypher") for t, ln in _split_statements(path.read_text(errors="replace"))]


def from_json(path: Path) -> list[Found]:
    try:
        data = json.loads(path.read_text())
    except Exception as e:
        return [Found(None, str(path), None, "json", f"INVALID_JSON:{type(e).__name__}")]
    items = data.get("queries", []) if isinstance(data, dict) else data
    out = []
    for idx, it in enumerate(items if isinstance(items, list) else []):
        q = it if isinstance(it, str) else next((it[k] for k in ("query", "cypher", "q") if isinstance(it, dict) and isinstance(it.get(k), str)), None)
        if q is not None:
            out.append(Found(q, f"{path}#{idx}", None, "json"))
    return out


def from_python(path: Path) -> tuple[list[Found], int]:
    """Return (found, skipped_non_cypher_count)."""
    try:
        tree = ast.parse(path.read_text(errors="replace"))
    except SyntaxError as e:
        return [Found(None, str(path), e.lineno, "python", "PYTHON_SYNTAX_ERROR")], 0
    out, skipped = [], 0
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in _EXEC_ATTRS):
            continue
        arg = node.args[0] if node.args else next((k.value for k in node.keywords if k.arg in ("query", "cypher", "statement")), None)
        if arg is None:
            continue
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            if looks_like_cypher(arg.value):
                out.append(Found(arg.value, str(path), arg.lineno, "python"))
            else:
                skipped += 1  # e.g. SQL passed to a DB-API cursor
        elif isinstance(arg, (ast.JoinedStr, ast.BinOp, ast.Name, ast.Call, ast.Attribute, ast.Subscript)):
            out.append(Found(None, str(path), arg.lineno, "python", f"DYNAMIC_QUERY:{type(arg).__name__}"))
    return out, skipped


def _rel(f: Path) -> str:
    try:
        return str(f.resolve().relative_to(Path.cwd().resolve()))
    except ValueError:
        return str(f)


def extract(paths: list[str]) -> dict:
    files, found, skipped = 0, [], 0
    for p in paths:
        root = Path(p)
        cand = [root] if root.is_file() else sorted(x for x in root.rglob("*") if x.is_file() and ".venv" not in x.parts and ".git" not in x.parts)
        for f in cand:
            suf = f.suffix.lower()
            if suf in (".cypher", ".cql"):
                found += from_cypher(f); files += 1
            elif suf == ".json":
                found += from_json(f); files += 1
            elif suf == ".py":
                r, s = from_python(f); found += r; skipped += s; files += 1
    found.sort(key=lambda x: (x.file.split("#")[0], x.line or 0, x.file))
    for x in found:
        x.file = _rel(Path(x.file.split("#")[0])) + ("#" + x.file.split("#")[1] if "#" in x.file else "")
    return {"files": files, "found": found, "skipped_non_cypher": skipped}
