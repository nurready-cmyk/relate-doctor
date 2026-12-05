# Demo video script — Relate Doctor (1 minute 50 seconds)

Language: English. Format: screen recording of a terminal + the HTML report in a browser.
Record at 1920×1080, terminal font large enough to read on a phone. No music with rights issues; voice-over or subtitles as below.

---

## 0:00–0:20 — The problem

**On screen:** terminal showing the demo project tree.

```bash
find examples/shop_app -type f | sort
```

**Voice-over / subtitles:**
> "This application was written for Neo4j — 58 Cypher queries across Python, JSON and .cypher files. We want to move it to Relate. Which queries will work? And here's the trickier question: which queries pass every check and are still dangerous?"

## 0:20–0:50 — Project check + first screen

**On screen:** run the check, then open the HTML report.

```bash
python -m relate_doctor check examples/shop_app --html report.html
```

**Voice-over / subtitles:**
> "Relate Doctor plans every query with the real Relate planner — EXPLAIN only, nothing is ever executed. 46 queries build a plan, 10 are rejected, 3 need review. Every rejection is linked to the official documentation and architecture decisions — where a link really exists, and honestly marked where it does not."

**On screen:** scroll the report: headline, cards, one rejected query with its documentation section (file, line, excerpt).

## 0:50–1:25 — The hidden risk

**On screen:** the AT RISK panel at the top of the report; click through the path: rejected declaration → property → the four dependent queries.

**Voice-over / subtitles:**
> "Here's what per-query checks can't see. The uniqueness declaration for Order.id uses the old Neo4j syntax — Relate rejects it. Yet four queries that use Order.id as a key pass planning. The graph connects the two facts. The fix is verified by the planner, and proven on the engine: without the constraint, two identical values coexist; with it, the second write is rejected."

**On screen (terminal):**

```cypher
MATCH (f:File)-[:CONTAINS]->(s:Query {status:'REJECTED'})-[:DECLARES]->(:Constraint)-[:ON]->(p:Property)
MATCH (q:Query {status:'PLAN_BUILT'})-[u:USES_KEY]->(p)
WHERE NOT EXISTS { (p)<-[:ON]-(:Constraint)<-[:DECLARES]-(:Query {status:'PLAN_BUILT'}) }
RETURN f.path, s.text, p.label, p.name, q.text, u.how
```

> "The judge can re-run this exact query against the store file in the repository."

## 1:25–1:50 — MCP for AI agents + honest limits

**On screen:** MCP config block from the README, then one live call.

```bash
echo '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"check_cypher","arguments":{"query":"MATCH (n) WHERE exists(n.x) RETURN n"}}}' | python -m relate_doctor serve-mcp
```

**Voice-over / subtitles:**
> "For AI agents, the same checks are MCP tools — so an agent can verify its Cypher before writing it into a project. One honest limit to end with: a built plan proves the planner accepted the query, not that it returns the right results. Relate Doctor is about knowing that before you migrate. 116 tests, three languages, one file store — link in the description."

---

## Subtitle file (SRT-ready text)

```
1
00:00:00,000 --> 00:00:20,000
This application was written for Neo4j — 58 Cypher queries across Python, JSON and .cypher files. We want to move it to Relate. Which queries will work? And which pass every check and are still dangerous?

2
00:00:20,000 --> 00:00:50,000
Relate Doctor plans every query with the real Relate planner — EXPLAIN only, nothing is ever executed. 46 build a plan, 10 are rejected, 3 need review. Every rejection is linked to official documentation and architecture decisions — honestly marked where no link exists.

3
00:00:50,000 --> 00:01:25,000
Here's what per-query checks can't see. The uniqueness declaration for Order.id is rejected — yet four queries using that key pass. The graph connects both facts. The fix is planner-verified and engine-proven. And the judge can re-run this exact query against the store file in the repository.

4
00:01:25,000 --> 00:01:50,000
For AI agents, the same checks are MCP tools. One honest limit: a built plan proves the planner accepted the query, not that results are correct. 116 tests, three languages, one file store.
```
