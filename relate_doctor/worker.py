"""Subprocess worker: reads a JSON list of queries on stdin, writes gate results as JSON on stdout.

Isolation: separate process, per-query alarm timeout, in-memory database only.
It does not open files or sockets itself; EXPLAIN was observed not to read LOAD CSV sources
(see tests). This is defence in depth, not a security boundary.
"""
import json, signal, sys
from .explain_gate import check, REVIEW_REQUIRED


class _Timeout(Exception):
    pass


def _alarm(_s, _f):
    raise _Timeout()


def main(per_query_seconds: int = 5) -> None:
    queries = json.load(sys.stdin)
    signal.signal(signal.SIGALRM, _alarm)
    out = []
    for q in queries:
        signal.alarm(per_query_seconds)
        try:
            out.append(check(q))
        except _Timeout:
            out.append({"status": REVIEW_REQUIRED, "error": None, "notifications": [], "warnings": ["TIMEOUT"], "plan_operators": []})
        except Exception as e:  # tool-side failure, never silently PLAN_BUILT
            out.append({"status": REVIEW_REQUIRED, "error": None, "notifications": [], "warnings": ["GATE_ERROR"],
                        "plan_operators": [], "tool_error": type(e).__name__})
        finally:
            signal.alarm(0)
    json.dump(out, sys.stdout)


if __name__ == "__main__":
    main()
