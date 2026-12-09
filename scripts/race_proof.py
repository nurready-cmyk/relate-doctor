"""What happens to `MERGE (u:User {name: $n})` under concurrent writers, with and without a constraint.

Needs a running Relate server (the Python package gives one connection, so it cannot race):

    relate serve -d :memory: --http 17474 --auth none
    python scripts/race_proof.py

Standard library only. Writes only to that throw-away in-memory server, under its own labels.
"""
from __future__ import annotations
import argparse, collections, json, sys, threading, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor


class Server:
    def __init__(self, url: str):
        self.url = url.rstrip("/") + "/db/neo4j/query/v2"

    def post(self, path: str = "", statement: str | None = None, parameters: dict | None = None):
        """(response body, error code or None)."""
        body = {} if statement is None else {"statement": statement, "parameters": parameters or {}}
        req = urllib.request.Request(self.url + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                out = json.load(r)
        except urllib.error.HTTPError as e:
            out = json.load(e)
        errors = out.get("errors")
        return out, errors[0]["code"] if errors else None

    def value(self, statement: str, parameters: dict | None = None):
        out, error = self.post("", statement, parameters)
        if error:
            raise RuntimeError(f"{error}: {statement}")
        return out["data"]["values"][0][0] if out["data"]["values"] else None


def overlapping_transactions(db: Server, label: str) -> dict:
    """Deterministic: two transactions are open at once, both MERGE the same name, then both commit."""
    merge = f"MERGE (u:{label} {{name: $n}})"
    txs = []
    for _ in range(2):
        out, _ = db.post("/tx")
        tx = "/tx/" + out["transaction"]["id"]
        db.post(tx, merge, {"n": "kim"})
        txs.append(tx)
    commits = [db.post(tx + "/commit")[1] or "committed" for tx in txs]
    return {"commits": commits, "nodes_named_kim": db.value(f"MATCH (u:{label} {{name: 'kim'}}) RETURN count(u)")}


def races(db: Server, label: str, keys: int, writers: int) -> dict:
    """`writers` requests are released together for each of `keys` names, one statement each, no retry."""
    merge = f"MERGE (u:{label} {{name: $n}})"
    errors: collections.Counter = collections.Counter()
    with ThreadPoolExecutor(writers) as pool:
        for k in range(keys):
            barrier = threading.Barrier(writers)

            def write(_):
                barrier.wait()
                return db.post("", merge, {"n": f"user-{k}"})[1]

            errors.update(e for e in pool.map(write, range(writers)) if e)
    duplicated = db.value(f"MATCH (u:{label}) WHERE u.name STARTS WITH 'user-' WITH u.name AS n, count(*) AS c WHERE c > 1 RETURN count(n)")
    nodes = db.value(f"MATCH (u:{label}) WHERE u.name STARTS WITH 'user-' RETURN count(u)")
    return {"keys": keys, "writers_per_key": writers, "keys_with_duplicates": duplicated,
            "nodes": nodes, "rejected_writes": dict(errors)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--url", default="http://127.0.0.1:17474")
    ap.add_argument("--keys", type=int, default=1000)
    ap.add_argument("--writers", type=int, default=8)
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    db = Server(a.url)
    try:
        version = json.load(urllib.request.urlopen(a.url, timeout=5))["neo4j_version"]
    except OSError as e:
        print(f"No Relate server at {a.url}: {e}", file=sys.stderr)
        return 1
    if db.value("MATCH (u) WHERE u:RaceFree OR u:RaceUnique RETURN count(u)"):
        print("The server already holds data from an earlier run: restart it.", file=sys.stderr)
        return 1
    db.post("", "CREATE CONSTRAINT FOR (u:RaceUnique) REQUIRE u.name IS UNIQUE")
    result = {"relate": version}
    for title, label in (("without_constraint", "RaceFree"), ("with_constraint", "RaceUnique")):
        result[title] = {"two_open_transactions": overlapping_transactions(db, label),
                         "races": races(db, label, a.keys, a.writers)}
    text = json.dumps(result, indent=2)
    print(text)
    print()
    for title, name in (("without_constraint", "Without the constraint"), ("with_constraint", "With the constraint   ")):
        r = result[title]["races"]
        print(f"{name}: {r['keys_with_duplicates']} of {r['keys']} names duplicated, "
              f"{sum(r['rejected_writes'].values())} writes refused")
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
