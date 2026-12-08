# Demo video script — Relate Doctor web app (1 minute 50 seconds)

Language: English. Format: screen recording of the browser at 1920×1080 (or 1440×900), font large enough to read on a phone. Voice-over or the subtitles below. No third-party music.

Prepare before recording:

```bash
python -m relate_doctor ui
```

Open `http://127.0.0.1:8620`. Nothing else runs — no accounts, no API keys.

---

## 0:00–0:20 — The problem

**On screen:** the start screen of the app.

**Voice-over / subtitles:**
> "This shop application was written for Neo4j — 58 Cypher queries across Python, JSON and .cypher files. We're moving it to Relate. Which queries will work? And here's the part everyone misses: which queries pass every check and are still dangerous?"

## 0:20–0:50 — One click to the result

**On screen:** click **Try the demo shop**. Real progress stages tick by. The result screen appears.

**Voice-over / subtitles:**
> "One click. The real Relate planner checks every query. Your queries are only planned with EXPLAIN, never executed, and the code stays on this machine. 46 build a plan, 10 are rejected, 3 need review. Looks almost done — but watch the red card."

## 0:50–1:10 — The hidden risk and its graph

**On screen:** the hidden-risk card; click **See the graph**. The column graph appears: file → rejected declaration → `Order.id` ← 4 queries ← file. Click a node to open its panel. Click **Show the Cypher**.

**Voice-over / subtitles:**
> "The uniqueness declaration for Order.id is written in old Neo4j 4 syntax — Neo4j 5 dropped it too — so Relate cannot create it. But four queries that use Order.id as a key pass planning. Per-query checks can't see this; the graph connects the two facts. And this is not a drawing: every node and edge comes from the store, and this Cypher is the exact query behind the picture."

## 1:10–1:35 — Prove it, then re-check

**On screen:** *Before / after* tab. Old and new constraint side by side. Click **Prove it**, then **Re-check with fix**. Show the outcome numbers.

**Voice-over / subtitles:**
> "The fix is written in modern syntax and verified by the planner. Prove it runs live in an empty in-memory database, with its own generated statements, never your queries: without the constraint, two identical order ids coexist; with it, the second write is rejected. Re-check applies the fix to a temporary copy — the original files are never touched — and the risk is gone: one to zero, rejections ten to nine."

## 1:35–1:50 — Honest limits

**On screen:** scroll to "Limits of this report" / the known limitations section of the README or report.

**Voice-over / subtitles:**
> "One honest limit to end with: a built plan proves the planner accepted the query — not that it returns the same results as Neo4j. 258 tests, an MCP server for AI agents, three languages, one file store. Relate Doctor — see what the planner rejects, before you migrate."

---

## Subtitle file (SRT-ready text)

```
1
00:00:00,000 --> 00:00:20,000
This shop application was written for Neo4j — 58 Cypher queries across Python, JSON and .cypher files. We're moving it to Relate. Which queries will work? And which pass every check and are still dangerous?

2
00:00:20,000 --> 00:00:50,000
One click. The real Relate planner checks every query. Your queries are only planned with EXPLAIN, never executed, and the code stays on this machine. 46 build a plan, 10 are rejected, 3 need review. Looks almost done — but watch the red card.

3
00:00:50,000 --> 00:01:10,000
The uniqueness declaration for Order.id was rejected — but four queries using that key pass. Per-query checks can't see this; the graph connects the two facts. Every node and edge comes from the store — and this Cypher is the exact query behind the picture.

4
00:01:10,000 --> 00:01:35,000
The fix is planner-verified. Prove it runs live in an empty in-memory database, with its own generated statements, never your queries: without the constraint, two identical order ids coexist; with it, the second write is rejected. Re-check applies the fix to a temporary copy — the risk is gone: one to zero, rejections ten to nine.

5
00:01:35,000 --> 00:01:50,000
One honest limit: a built plan proves the planner accepted the query — not that results match Neo4j. 258 tests, an MCP server for AI agents, three languages, one file store. Relate Doctor — see what the planner rejects, before you migrate.
```
