"""Extract Cypher from JavaScript and TypeScript with a real parser (tree-sitter).

Same contract as the Python extractor: only provably static strings passed directly to
.run / .query / .execute / .executeQuery are planned. Everything else is reported for review,
never guessed. A file the parser cannot read completely is reported as a whole.
"""
from __future__ import annotations
import re
from pathlib import Path

SUFFIXES = {".js": "javascript", ".jsx": "javascript", ".mjs": "javascript", ".cjs": "javascript",
            ".ts": "typescript", ".mts": "typescript", ".cts": "typescript", ".tsx": "tsx"}
_METHODS = {"run", "query", "execute", "executeQuery"}
# The Neo4j JavaScript driver runs queries with .run and .executeQuery. .query and .execute are
# wrapper names shared with many unrelated libraries, so a non-static argument to them is reported
# only when the receiver looks like a database. (A wrapper still ends in .run, which is reported.)
_DRIVER_METHODS = {"run", "executeQuery"}
_DB_RECEIVER = re.compile(r"neo|graph|db|database|driver|session|tx|trx|transaction|cypher", re.I)
# without one of these there is nothing to extract, whatever else the file contains
_CALL_HINT = re.compile(rb"\.\s*(run|query|execute|executeQuery)\b")
_OBJECT_KEYS = {"text", "query", "cypher", "statement"}
_FUNCTIONS = {"arrow_function", "function_expression", "function", "generator_function"}
# nodes whose identifier children create or change a binding
_PATTERNS = {"object_pattern", "array_pattern", "rest_pattern", "pair_pattern", "object_assignment_pattern",
             "assignment_pattern", "formal_parameters", "required_parameter", "optional_parameter",
             "import_clause", "namespace_import", "import_specifier"}
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "v": "\v"}
_ESCAPE = re.compile(r"\\(u\{([0-9a-fA-F]+)\}|u([0-9a-fA-F]{4})|x([0-9a-fA-F]{2})|\r\n|[\s\S])")


def _parser(language: str):
    import tree_sitter
    if language == "javascript":
        import tree_sitter_javascript as grammar
        lang = grammar.language()
    else:
        import tree_sitter_typescript as grammar
        lang = grammar.language_tsx() if language == "tsx" else grammar.language_typescript()
    return tree_sitter.Parser(tree_sitter.Language(lang))


def _walk(node):
    stack = [node]
    while stack:
        n = stack.pop()
        yield n
        stack.extend(reversed(n.children))


def _text(node) -> str:
    return node.text.decode("utf-8", errors="replace")


def _decode(body: str) -> str | None:
    """JavaScript string escapes. None for legacy octal, whose meaning depends on the mode."""
    bad = []

    def one(m):
        token = m.group(1)
        hexa = m.group(2) or m.group(3) or m.group(4)
        if hexa:
            code = int(hexa, 16)
            if code > 0x10FFFF:
                bad.append(token)
                return ""
            return chr(code)
        if token in ("\r\n", "\n", "\r", "\u2028", "\u2029"):
            return ""                       # line continuation
        if token in "123456789" or (token == "0" and body[m.end():m.end() + 1].isdigit()) or token in ("u", "x"):
            bad.append(token)
            return ""
        return "\0" if token == "0" else _ESCAPES.get(token, token)

    out = _ESCAPE.sub(one, body.replace("\r\n", "\n"))
    return None if bad else out


_SCOPE_FUNCTIONS = {"arrow_function", "function_expression", "function", "function_declaration", "method_definition",
                    "generator_function", "generator_function_declaration", "program"}


def _enclosing_function(node):
    while node.parent is not None and node.type not in _SCOPE_FUNCTIONS:
        node = node.parent
    return node


def _skip_export(node):
    return node.parent if node is not None and node.type == "export_statement" else node


def _declaration_of(ident):
    """(scope node, declarator or None) if this identifier declares a name, else None."""
    child, node = ident, ident.parent
    while node is not None:
        field = node.child_by_field_name
        if node.type == "variable_declarator":
            if field("name") != child:
                return None
            decl = node.parent
            if decl.type == "variable_declaration":          # var: function scoped
                return _enclosing_function(decl), node
            scope = _skip_export(decl.parent)
            if scope.type in ("switch_case", "switch_default"):   # the whole switch body is one scope
                scope = scope.parent
            return scope, node
        if node.type == "formal_parameters":
            return node.parent, None
        if node.type == "arrow_function":
            return (node, None) if field("parameter") == child else None
        if node.type == "catch_clause":
            return (node, None) if field("parameter") == child else None
        if node.type == "for_in_statement":
            return (node, None) if field("left") == child else None
        if node.type == "import_statement":
            return _enclosing_function(node), None
        if node.type in ("function_declaration", "class_declaration", "generator_function_declaration"):
            return (_skip_export(node.parent), None) if field("name") == child else None
        if node.type == "function_expression":
            return (node, None) if field("name") == child else None
        if node.type not in _PATTERNS:
            return None
        child, node = node, node.parent
    return None


def _bindings(root) -> dict:
    """name -> {scope id: [declarator or None, ...]}"""
    out: dict = {}
    for n in _walk(root):
        if n.type not in ("identifier", "shorthand_property_identifier_pattern") or n.parent is None:
            continue
        found = _declaration_of(n)
        if found:
            out.setdefault(_text(n), {}).setdefault(found[0].id, []).append(found[1])
    return out


def _lookup(use, bindings):
    """The `const` declarator this identifier refers to, following lexical scoping."""
    scopes = bindings.get(_text(use), {})
    node = use.parent
    while node is not None:
        if node.id in scopes:
            declared = scopes[node.id]
            declarator = declared[0] if len(declared) == 1 else None
            if declarator is None or declarator.child_by_field_name("name").type != "identifier":
                return None
            declaration = declarator.parent
            if declaration.type != "lexical_declaration" or declaration.children[0].type != "const":
                return None
            return declarator
        node = node.parent
    return None


def _resolve(node, bindings, depth=0) -> str | None:
    """The string a node is provably equal to, else None."""
    if node is None or depth > 8:
        return None
    t = node.type
    if t == "string":
        return _decode(_text(node)[1:-1])
    if t == "template_string":
        if any(c.type == "template_substitution" for c in node.children):
            return None
        return _decode(_text(node)[1:-1])
    if t in ("parenthesized_expression", "as_expression", "satisfies_expression", "non_null_expression"):
        return _resolve(node.named_children[0], bindings, depth + 1) if node.named_children else None
    if t == "binary_expression" and _text(node.child_by_field_name("operator")) == "+":
        left = _resolve(node.child_by_field_name("left"), bindings, depth + 1)
        right = _resolve(node.child_by_field_name("right"), bindings, depth + 1)
        return None if left is None or right is None else left + right
    if t == "call_expression":                      # ['MATCH ...', 'RETURN ...'].join('\n')
        function, args = node.child_by_field_name("function"), node.child_by_field_name("arguments")
        if function is None or function.type != "member_expression" or args is None or args.type != "arguments":
            return None
        target = function.child_by_field_name("object")
        if _text(function.child_by_field_name("property")) != "join" or target.type != "array":
            return None
        values = [c for c in args.named_children if c.type != "comment"]
        separator = "," if not values else _resolve(values[0], bindings, depth + 1)
        parts = [_resolve(c, bindings, depth + 1) for c in target.named_children if c.type != "comment"]
        if separator is None or len(values) > 1 or any(p is None for p in parts) or ",," in _text(target).replace(" ", ""):
            return None
        return separator.join(parts)
    if t == "identifier":
        declarator = _lookup(node, bindings)
        return _resolve(declarator.child_by_field_name("value"), bindings, depth + 1) if declarator is not None else None
    return None


def _first_argument(call):
    args = call.child_by_field_name("arguments")
    if args is None:
        return None
    if args.type == "template_string":       # tagged call: x.run`...`
        return args
    named = [c for c in args.named_children if c.type != "comment"]
    return named[0] if named else None


def scan(path: Path) -> tuple[list[tuple[str | None, int, str | None]], int]:
    """Return ([(text or None, line, reason)], skipped_non_cypher)."""
    from .extract import looks_like_cypher
    try:
        parser = _parser(SUFFIXES[path.suffix.lower()])
    except ImportError:
        return [(None, 1, "JS_PARSER_UNAVAILABLE")], 0
    source = path.read_bytes()
    if not _CALL_HINT.search(source):
        return [], 0
    tree = parser.parse(source)
    if tree.root_node.has_error:
        bad = next((n for n in _walk(tree.root_node) if n.is_error or n.is_missing), tree.root_node)
        return [(None, bad.start_point[0] + 1, "JS_SYNTAX_ERROR")], 0
    bindings = _bindings(tree.root_node)
    out, skipped = [], 0
    for node in _walk(tree.root_node):
        if node.type != "call_expression":
            continue
        function = node.child_by_field_name("function")
        if function is None or function.type != "member_expression":
            continue
        method = _text(function.child_by_field_name("property"))
        if method not in _METHODS:
            continue
        arg = _first_argument(node)
        if arg is None or arg.type in _FUNCTIONS or arg.type in ("number", "true", "false", "null", "undefined", "regex"):
            continue
        line = arg.start_point[0] + 1
        report_dynamic = method in _DRIVER_METHODS or bool(
            _DB_RECEIVER.search(_text(function.child_by_field_name("object")).split(".")[-1]))
        if arg.type == "object":
            keys = {_text(k).strip("'\"") for p in arg.named_children
                    for k in [p.child_by_field_name("key") or p] if p.type in ("pair", "shorthand_property_identifier")}
            if report_dynamic and (method == "executeQuery" or keys & _OBJECT_KEYS):
                out.append((None, line, "DYNAMIC_QUERY:object"))
            continue
        text = _resolve(arg, bindings)
        if text is None:
            if report_dynamic:
                out.append((None, line, f"DYNAMIC_QUERY:{arg.type}"))
        elif looks_like_cypher(text):
            out.append((text, line, None))
        else:
            skipped += 1
    return out, skipped
