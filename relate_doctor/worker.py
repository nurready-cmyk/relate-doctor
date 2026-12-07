"""Subprocess worker: reads a JSON list of queries on stdin, writes gate results as JSON on stdout.

Isolation: separate process, per-query time limit, in-memory database only.
It does not open files or sockets itself; EXPLAIN was observed not to read LOAD CSV sources
(see tests). This is defence in depth, not a security boundary.
"""
import json, signal, sys, threading
from .explain_gate import check, REVIEW_REQUIRED


class _Timeout(Exception):
    pass


def _alarm(_s, _f):
    raise _Timeout()


def _with_limit(query: str, seconds: int) -> dict:
    """Per-query time limit: an OS alarm where there is one, otherwise (Windows) a watched thread."""
    if hasattr(signal, "SIGALRM"):
        signal.signal(signal.SIGALRM, _alarm)
        signal.alarm(seconds)
        try:
            return check(query)
        finally:
            signal.alarm(0)
    done: list = []

    def work():
        try:
            done.append((True, check(query)))
        except BaseException as e:      # handed to the caller, never swallowed
            done.append((False, e))

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(seconds)
    if not done:
        raise _Timeout()
    ok, value = done[0]
    if ok:
        return value
    raise value


def main(per_query_seconds: int = 5) -> None:
    queries = json.load(sys.stdin)
    out = []
    for q in queries:
        try:
            out.append(_with_limit(q, per_query_seconds))
        except _Timeout:
            out.append({"status": REVIEW_REQUIRED, "error": None, "notifications": [], "warnings": ["TIMEOUT"], "plan_operators": []})
        except Exception as e:  # tool-side failure, never silently PLAN_BUILT
            out.append({"status": REVIEW_REQUIRED, "error": None, "notifications": [], "warnings": ["GATE_ERROR"],
                        "plan_operators": [], "tool_error": type(e).__name__})
    json.dump(out, sys.stdout)


if __name__ == "__main__":
    main()
