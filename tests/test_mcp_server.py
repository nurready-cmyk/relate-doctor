"""MCP stdio server: tested with real JSON-RPC calls over a subprocess, no mocks."""
import json, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class McpClient:
    def __init__(self):
        self.proc = subprocess.Popen([sys.executable, "-m", "relate_doctor.mcp_server"],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, cwd=ROOT)
        self.next_id = 0

    def call(self, method, params=None):
        self.next_id += 1
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.next_id, "method": method,
                                          "params": params or {}}) + "\n")
        self.proc.stdin.flush()
        return json.loads(self.proc.stdout.readline())

    def notify(self, method):
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": method}) + "\n")
        self.proc.stdin.flush()

    def tool(self, name, **arguments):
        r = self.call("tools/call", {"name": name, "arguments": arguments})
        assert "error" not in r, r
        content = r["result"]["content"][0]
        return json.loads(content["text"]), r["result"]

    def close(self):
        self.proc.stdin.close()
        self.proc.wait(timeout=30)


import pytest


@pytest.fixture()
def client():
    c = McpClient()
    r = c.call("initialize", {"protocolVersion": "2025-06-18", "clientInfo": {"name": "test", "version": "0"}})
    assert r["result"]["serverInfo"]["name"] == "relate-doctor" and r["result"]["protocolVersion"]
    c.notify("notifications/initialized")
    yield c
    c.close()


def test_tools_list(client):
    r = client.call("tools/list")
    tools = {t["name"]: t for t in r["result"]["tools"]}
    assert set(tools) == {"check_cypher", "check_project_risks", "verify_rewrite", "migration_patch"}
    assert tools["verify_rewrite"]["inputSchema"]["required"] == ["original", "rewritten"]
    assert tools["check_cypher"]["inputSchema"]["required"] == ["query"]
    assert "never executed" in tools["check_cypher"]["description"] or "never executed" in json.dumps(tools)


def test_check_cypher_plan_built(client):
    payload, _ = client.tool("check_cypher", query="MATCH (n:Person) RETURN n")
    assert payload["status"] == "PLAN_BUILT" and "never executed" in payload["note"]


def test_check_cypher_rejected_with_verified_fix(client):
    payload, _ = client.tool("check_cypher", query="MATCH (n) WHERE exists(n.x) RETURN n")
    assert payload["status"] == "REJECTED"
    assert payload["engine_error"]["kind"] == "InvalidPropertyExistence"
    assert payload["fix"]["verification"] == "PLAN_BUILT"
    assert payload["fix"]["semantic_equivalence"] == "NOT_CHECKED"


def test_check_cypher_never_executes(client):
    payload, _ = client.tool("check_cypher", query="CREATE (:ShouldNotExist)")
    assert payload["status"] == "PLAN_BUILT"  # planned only; nothing was written anywhere


def test_check_project_risks_on_demo(client):
    payload, _ = client.tool("check_project_risks", path="examples/shop_app")
    risks = payload["hidden_risks"]
    assert len(risks) == 1 and (risks[0]["label"], risks[0]["property"]) == ("Order", "id")
    assert len(payload["graph_paths"]) == 4
    assert "MATCH (f:File)" in payload["graph_query"]


def test_protocol_errors(client):
    r = client.call("tools/call", {"name": "no_such_tool", "arguments": {}})
    assert r["error"]["code"] == -32602
    r = client.call("tools/call", {"name": "check_cypher", "arguments": {}})
    assert r["error"]["code"] == -32602
    r = client.call("no/such.method")
    assert r["error"]["code"] == -32601
    r = client.call("ping")
    assert r["result"] == {}


OLD_DECL = "CREATE CONSTRAINT ON (n:User) ASSERT n.username IS UNIQUE"


@pytest.mark.parametrize("rewritten,verdict", [
    ("CREATE CONSTRAINT user_username IF NOT EXISTS FOR (n:User) REQUIRE n.username IS UNIQUE", "REWRITE_ACCEPTED"),
    ("CREATE CONSTRAINT FOR (n:User) REQUIRE n.email IS UNIQUE", "GUARANTEE_CHANGED"),   # a plausible wrong rewrite
    ("CREATE CONSTRAINT FOR (n:Users) REQUIRE n.username IS UNIQUE", "GUARANTEE_CHANGED"),
    ("CREATE CONSTRAINT ON (n:User) ASSERT n.username IS UNIQUE", "REWRITE_REJECTED"),
    ("CREATE INDEX FOR (n:User) ON (n.username)", "GUARANTEE_CHANGED"),                   # an index guarantees nothing
])
def test_verify_rewrite_of_a_declaration(client, rewritten, verdict):
    payload, _ = client.tool("verify_rewrite", original=OLD_DECL, rewritten=rewritten)
    assert payload["original"]["status"] == "REJECTED"
    assert payload["verdict"] == verdict, payload
    assert "neither statement was executed" in payload["note"]


def test_verify_rewrite_flags_a_renamed_label(client):
    payload, _ = client.tool("verify_rewrite", original="MATCH (u:User {username: $n}) RETURN u.name",
                             rewritten="MATCH (u:Person {username: $n}) RETURN u.name")
    assert payload["rewritten"]["status"] == "PLAN_BUILT" and payload["verdict"] == "NEEDS_REVIEW"
    assert payload["names"]["dropped"] == ["User"] and payload["names"]["added"] == ["Person"]
    same, _ = client.tool("verify_rewrite", original="MATCH (n:Movie) WHERE exists(n.tagline) AND n.year > 2000 RETURN n",
                          rewritten="MATCH (n:Movie) WHERE n.tagline IS NOT NULL AND n.year > 2000 RETURN n")
    assert same["verdict"] == "REWRITE_ACCEPTED" and same["logic"]["removed"] == same["logic"]["added"] == []


@pytest.mark.parametrize("original,rewritten,removed,added", [
    ("MATCH (u:User) WHERE u.age > 18 RETURN u", "MATCH (u:User) WHERE u.age < 18 RETURN u", [">"], ["<"]),
    ("MATCH (u:User {role: 'admin'}) RETURN u", "MATCH (u:User {role: 'user'}) RETURN u", ["'admin'"], ["'user'"]),
    ("MATCH (a)-[:KNOWS]->(b) RETURN b", "MATCH (a)<-[:KNOWS]-(b) RETURN b", [">"], ["<"]),
])
def test_verify_rewrite_flags_changed_logic(client, original, rewritten, removed, added):
    payload, _ = client.tool("verify_rewrite", original=original, rewritten=rewritten)
    assert payload["rewritten"]["status"] == "PLAN_BUILT" and payload["verdict"] == "NEEDS_REVIEW"
    assert (payload["logic"]["removed"], payload["logic"]["added"]) == (removed, added)


def test_verify_rewrite_flags_a_read_turned_into_a_write(client):
    payload, _ = client.tool("verify_rewrite", original="MATCH (n:User) RETURN n", rewritten="MATCH (n:User) DETACH DELETE n")
    assert payload["verdict"] == "NEEDS_REVIEW" and payload["logic"]["new_writes"] == ["DELETE", "DETACH"]


def test_verify_rewrite_never_executes(client):
    payload, _ = client.tool("verify_rewrite", original="MATCH (n) DETACH DELETE n",
                             rewritten="MATCH (n) DETACH DELETE n")
    assert payload["rewritten"]["status"] in ("PLAN_BUILT", "REVIEW_REQUIRED")
    again, _ = client.tool("check_cypher", query="MATCH (n) RETURN count(n) AS c")
    assert again["status"] == "PLAN_BUILT"


def test_migration_patch_leaves_the_project_untouched(client, tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    files = {"schema.cypher": OLD_DECL + ";\n",
             "app.py": 'def f(s):\n    s.run("MATCH (u:User {username: $n}) RETURN u")\n'}
    for name, text in files.items():
        (root / name).write_text(text, encoding="utf-8")
    payload, _ = client.tool("migration_patch", path=str(root))
    assert payload["files"] == ["schema.cypher"] and "REQUIRE n.username IS UNIQUE" in payload["patch"]
    assert (payload["before"]["planning"]["REJECTED"], payload["after"]["planning"]["REJECTED"]) == (1, 0)
    assert (payload["before"]["lost_guarantees"], payload["after"]["lost_guarantees"]) == (1, 0)
    assert "git apply" in payload["how_to_apply"]
    assert {n: (root / n).read_text(encoding="utf-8") for n in files} == files
