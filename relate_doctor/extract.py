"""Extract Cypher statements with file/line from .cypher/.cql, .json, .py, JavaScript and TypeScript files.

Only STATIC strings are extracted. Anything built dynamically (f-strings, concatenation,
variables) is reported as an unresolved DYNAMIC_QUERY - its content is never guessed.
"""
from __future__ import annotations
import ast, json, re, warnings
from dataclasses import dataclass
from pathlib import Path
from . import js_extract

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


# statements that share a first keyword with Cypher but are only valid SQL
_SQL_ONLY = re.compile(
    r"^\s*(CREATE\s+(OR\s+REPLACE\s+)?((TEMP|TEMPORARY|UNIQUE)\s+)?(TABLE|VIEW|SEQUENCE|EXTENSION|SCHEMA|TRIGGER|TYPE)\b"
    r"|CREATE\s+(UNIQUE\s+)?INDEX\s+(IF\s+NOT\s+EXISTS\s+)?[\w\"]+\s+ON\s+[\w\".]+\s*\("
    r"|DROP\s+(TABLE|VIEW|SEQUENCE|SCHEMA)\b|DELETE\s+FROM\b|SHOW\s+TABLES\b|WITH\s+(RECURSIVE\s+)?\w+\s+AS\s*\()", re.I)


def looks_like_cypher(s: str) -> bool:
    return bool(_CYPHER_START.match(s)) and not _SQL_ONLY.match(s)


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
    return [Found(t, str(path), ln, "cypher") for t, ln in _split_statements(path.read_text(encoding="utf-8-sig", errors="replace"))]


def from_json(path: Path) -> list[Found]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception as e:
        return [Found(None, str(path), None, "json", f"INVALID_JSON:{type(e).__name__}")]
    items = data.get("queries", []) if isinstance(data, dict) else data
    out = []
    for idx, it in enumerate(items if isinstance(items, list) else []):
        q = it if isinstance(it, str) else next((it[k] for k in ("query", "cypher", "q") if isinstance(it, dict) and isinstance(it.get(k), str)), None)
        # a bare JSON array may hold anything; only an explicit "queries" key makes every string a query
        if q is not None and (isinstance(data, dict) or looks_like_cypher(q)):
            out.append(Found(q, f"{path}#{idx}", None, "json"))
    return out


# `x.run(...)` on these modules starts a process or server, not a query
_NOT_A_DATABASE = {"uvicorn", "subprocess", "asyncio", "unittest", "runpy"}
_PASS_NAMES = {"dedent", "Query", "LiteralString"}   # take one string and keep its Cypher text


def _call_name(func) -> str | None:
    return func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else None


def _strip_wrappers(expr, passthrough: set[str]):
    """Peel transforms that cannot change the Cypher text: dedent(x), cast(T, x), x.strip(), pass-through helpers."""
    while isinstance(expr, ast.Call):
        name = _call_name(expr.func)
        if name == "strip" and isinstance(expr.func, ast.Attribute) and not expr.args:
            expr = expr.func.value
        elif name == "cast" and len(expr.args) == 2:
            expr = expr.args[1]
        elif (name in _PASS_NAMES or name in passthrough) and len(expr.args) >= 1 and not (name in passthrough and len(expr.args) != 1):
            expr = expr.args[0]
        else:
            break
    return expr


def _passthrough_functions(tree) -> set[str]:
    """Local helpers such as `def query(q): return cast(str, dedent(q).strip())`."""
    found = set()
    for fn in ast.walk(tree):
        if isinstance(fn, ast.FunctionDef) and len(fn.args.args) == 1:
            body = [b for b in fn.body if not (isinstance(b, ast.Expr) and isinstance(b.value, ast.Constant))]
            if len(body) == 1 and isinstance(body[0], ast.Return) and body[0].value is not None:
                core = _strip_wrappers(body[0].value, set())
                if isinstance(core, ast.Name) and core.id == fn.args.args[0].arg:
                    found.add(fn.name)
    return found


class _Scope:
    """Names bound in one function/module. A name resolves only if bound exactly once, by `name = <expr>`."""

    def __init__(self, node, parent):
        self.parent, self.count, self.value = parent, {}, {}
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            a = node.args
            for arg in a.posonlyargs + a.args + a.kwonlyargs + [x for x in (a.vararg, a.kwarg) if x]:
                self.count[arg.arg] = self.count.get(arg.arg, 0) + 1

    def bind(self, name, value=None):
        self.count[name] = self.count.get(name, 0) + 1
        if value is not None:
            self.value[name] = value

    def lookup(self, name):
        if name in self.count:
            if self.count[name] == 1 and name in self.value:
                return self.value[name], self
            return None, None          # rebound, a parameter, a loop variable...: do not guess
        return self.parent.lookup(name) if self.parent else (None, None)


def _resolve(expr, scope, passthrough, depth=0):
    """Return (text, line) when expr is provably a constant string, else None."""
    if depth > 8:
        return None
    expr = _strip_wrappers(expr, passthrough)
    if isinstance(expr, ast.Constant) and isinstance(expr.value, str):
        return expr.value, expr.lineno
    if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Add):
        left, right = _resolve(expr.left, scope, passthrough, depth + 1), _resolve(expr.right, scope, passthrough, depth + 1)
        return (left[0] + right[0], left[1]) if left and right else None
    if isinstance(expr, ast.Name):
        value, owner = scope.lookup(expr.id)
        return _resolve(value, owner, passthrough, depth + 1) if value is not None else None
    return None


def from_python(path: Path) -> tuple[list[Found], int]:
    """Return (found, skipped_non_cypher_count)."""
    try:
        with warnings.catch_warnings():          # their code's escape warnings are not our findings
            warnings.simplefilter("ignore")
            tree = ast.parse(path.read_text(encoding="utf-8-sig", errors="replace"))
    except SyntaxError as e:
        return [Found(None, str(path), e.lineno, "python", "PYTHON_SYNTAX_ERROR")], 0
    passthrough = _passthrough_functions(tree)
    calls: list[tuple[ast.Call, _Scope]] = []

    def visit(node, scope):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
                if not isinstance(child, ast.Lambda):
                    scope.bind(child.name)
                visit(child, _Scope(child, scope))
                continue
            if isinstance(child, ast.Assign) and len(child.targets) == 1 and isinstance(child.targets[0], ast.Name):
                scope.bind(child.targets[0].id, child.value)
                visit(child.value, scope) if not isinstance(child.value, ast.Call) else visit(ast.Expr(value=child.value), scope)
                continue
            if isinstance(child, ast.Name) and isinstance(child.ctx, (ast.Store, ast.Del)):
                scope.bind(child.id)
            if isinstance(child, ast.Call):
                calls.append((child, scope))
            visit(child, scope)

    module = _Scope(tree, None)
    visit(tree, module)
    out, skipped = [], 0
    for node, scope in calls:       # resolved after the walk, so every binding is known
        if not (isinstance(node.func, ast.Attribute) and node.func.attr in _EXEC_ATTRS):
            continue
        if isinstance(node.func.value, ast.Name) and node.func.value.id in _NOT_A_DATABASE:
            continue
        arg = node.args[0] if node.args else next((k.value for k in node.keywords if k.arg in ("query", "cypher", "statement", "query_")), None)
        if arg is None:
            continue
        resolved = _resolve(arg, scope, passthrough)
        if resolved:
            if looks_like_cypher(resolved[0]):
                out.append(Found(resolved[0], str(path), resolved[1], "python"))
            else:
                skipped += 1  # e.g. SQL passed to a DB-API cursor
        elif isinstance(arg, (ast.JoinedStr, ast.BinOp, ast.Name, ast.Call, ast.Attribute, ast.Subscript)):
            out.append(Found(None, str(path), arg.lineno, "python", f"DYNAMIC_QUERY:{type(arg).__name__}"))
    return out, skipped


def from_js(path: Path) -> tuple[list[Found], int]:
    found, skipped = js_extract.scan(path)
    return [Found(text, str(path), line, "javascript", reason) for text, line, reason in found], skipped


# third-party code is never the project's own queries; build output is skipped for JavaScript only,
# because "build" or "coverage" can be an ordinary package name elsewhere
_DEPENDENCY_DIRS = {".venv", ".git", "node_modules", "bower_components"}
_JS_OUTPUT_DIRS = {"dist", "build", ".next", "coverage"}
# editor and compiler settings: JSON with comments, never saved queries
_CONFIG_JSON = re.compile(r"^((ts|js)config.*|\.eslintrc|devcontainer)\.json$", re.I)
_UI_COMPONENTS = {".vue", ".svelte"}
# languages we cannot read yet: a file that talks to Neo4j is reported, never silently ignored
_UNREAD_LANGUAGES = _UI_COMPONENTS | {".java", ".kt", ".kts", ".scala", ".groovy", ".clj", ".go", ".cs", ".rb", ".php",
                                      ".rs", ".ex", ".exs", ".swift", ".dart", ".ipynb"}
_USES_NEO4J = re.compile(r"\.run\s*\(|executeQuery|ExecuteQuery|@Query\b|\b(MATCH|MERGE)\s*\(")
_QUOTED_CYPHER = re.compile(r"""["'`](?:\s|\\n)*(?:OPTIONAL\s+MATCH|MATCH|MERGE|CREATE)\s*\(""")
SUPPORTED_SUFFIXES = {".cypher", ".cql", ".json", ".py"} | set(js_extract.SUFFIXES)
READ_SUFFIXES = SUPPORTED_SUFFIXES | _UNREAD_LANGUAGES

# bounds for the directory scan (the zip upload path has its own stricter limits in web/server.py);
# whatever crosses a limit is REPORTED with a SCAN_LIMIT reason, so coverage turns PARTIAL — never silently skipped
MAX_SCAN_FILES = 20_000
MAX_SCAN_FILE_BYTES = 5 * 1024 * 1024
MAX_SCAN_TOTAL_BYTES = 200 * 1024 * 1024


def _skip(path: Path, root: Path) -> bool:
    folders = set(path.relative_to(root).parts[:-1]) if root.is_dir() else set()
    suffix = path.suffix.lower()
    if folders & _DEPENDENCY_DIRS or path.name.endswith((".min.js", "-min.js")):
        return True
    if suffix in js_extract.SUFFIXES and folders & _JS_OUTPUT_DIRS:
        return True
    return suffix == ".json" and bool(_CONFIG_JSON.match(path.name) or folders & {".vscode", ".devcontainer"})


def _rel(f: Path) -> str:
    try:
        return (f.parent.resolve() / f.name).relative_to(Path.cwd().resolve()).as_posix()   # a link keeps its own name
    except ValueError:
        return f.as_posix()


def _is_junk(f: Path) -> bool:
    """macOS Finder artifacts and VCS internals are never project queries."""
    return f.name.startswith("._") or f.name == ".DS_Store" or "__MACOSX" in f.parts


def _read(f: Path) -> tuple[list[Found], int, int]:
    """(found, skipped_non_cypher, counted_as_scanned) for one file."""
    suf = f.suffix.lower()
    if suf in (".cypher", ".cql"):
        return from_cypher(f), 0, 1
    if suf == ".json":
        return from_json(f), 0, 1
    if suf == ".py":
        return (*from_python(f), 1)
    if suf in js_extract.SUFFIXES:
        return (*from_js(f), 1)
    if suf in _UNREAD_LANGUAGES:
        src = f.read_text(encoding="utf-8-sig", errors="replace")
        if ("neo4j" in src.lower() and _USES_NEO4J.search(src)) or _QUOTED_CYPHER.search(src):
            return [Found(None, str(f), 1, "unread", "UNSUPPORTED_SOURCE:" + suf)], 0, 1
    return [], 0, 0


def extract(paths: list[str]) -> dict:
    files, found, skipped = 0, [], 0
    for p in paths:
        root = Path(p)
        if not root.exists():
            raise FileNotFoundError(f"path does not exist: {p}")
        cand = [root] if root.is_file() else sorted(
            x for x in root.rglob("*") if (x.is_file() or x.is_symlink()) and not _skip(x, root) and not _is_junk(x))
        if len(cand) > MAX_SCAN_FILES:
            found.append(Found(None, str(root), 1, "unread", f"SCAN_LIMIT:FILES:{MAX_SCAN_FILES}"))
            cand = cand[:MAX_SCAN_FILES]
        scanned_bytes = 0
        for f in cand:
            # a link that leaves the project must not pull outside files into the report
            if root.is_dir() and f.is_symlink() and not f.resolve().is_relative_to(root.resolve()):
                if f.is_dir() or f.suffix.lower() in READ_SUFFIXES:
                    found.append(Found(None, str(f), 1, "link", "OUTSIDE_PROJECT_LINK")); files += 1
                continue
            if not f.is_file():
                continue
            try:
                size = f.stat().st_size
                if size > MAX_SCAN_FILE_BYTES:
                    r, s, n = [Found(None, str(f), 1, "unread", "SCAN_LIMIT:FILE_BYTES")], 0, 1
                elif scanned_bytes + size > MAX_SCAN_TOTAL_BYTES:
                    # the read budget is spent; stop here — the marker turns coverage PARTIAL
                    found.append(Found(None, str(f), 1, "unread", "SCAN_LIMIT:TOTAL_BYTES")); files += 1
                    break
                else:
                    scanned_bytes += size
                    r, s, n = _read(f)
            except (RecursionError, MemoryError, ValueError, OSError) as e:   # one odd file never stops the check
                r, s, n = [Found(None, str(f), 1, "unread", f"UNREADABLE_FILE:{type(e).__name__}")], 0, 1
            found += r; skipped += s; files += n
    found.sort(key=lambda x: (x.file.split("#")[0], x.line or 0, x.file))
    for x in found:
        x.file = _rel(Path(x.file.split("#")[0])) + ("#" + x.file.split("#")[1] if "#" in x.file else "")
    return {"files": files, "found": found, "skipped_non_cypher": skipped}
