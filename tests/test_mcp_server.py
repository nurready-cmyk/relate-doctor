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
    assert set(tools) == {"check_cypher", "check_project_risks"}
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
