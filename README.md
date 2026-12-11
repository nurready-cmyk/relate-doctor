**🇬🇧 [English](README.md) · 🇪🇸 [Español](README.es.md) · 🇷🇺 [Русский](README.ru.md)**

# Relate Doctor

## Two people sign up as `alex`. Both get in.

No error. No warning. Every query passed its check.

All it takes is **one schema line that does not survive the move from Neo4j to Relate**. The database cannot create the rule, the code that relied on it still runs, and nobody is told. We found exactly such a line in **an official Neo4j example**.

**Relate Doctor finds it before your users do, shows you why as a path in a graph, and writes the fix.**

<a href="https://youtu.be/JuQEoV9zSPI"><img src="docs/img/video-button.jpg" width="640" alt="Watch the 1:48 demo video"></a>

### 👉 [**Try it now in your browser**](https://nurready-cmyk.github.io/relate-doctor/demo/live.html) — real Relate, no install. **Paste a link to any public GitHub repository** (or your own Cypher) and get its risks in seconds, or [walk through the app](https://nurready-cmyk.github.io/relate-doctor/demo/index.html) (recorded run).

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/nurready-cmyk/relate-doctor) — the full app in the cloud, nothing on your computer: upload your project as a zip. The live page opens in seconds; a Codespace takes a minute or two to start.

🤖 **Works with your AI coding agent.** Claude, Cursor or any MCP client can call Relate Doctor: the AI proposes a rewrite, the real Relate planner decides, and a rewrite that quietly protects a different property is caught. [How](#mcp-ai-agents)

[![CI](https://github.com/nurready-cmyk/relate-doctor/actions/workflows/ci.yml/badge.svg)](https://github.com/nurready-cmyk/relate-doctor/actions/workflows/ci.yml)
![Relate](https://img.shields.io/badge/Relate-embedded%20%2B%20WebAssembly-e8432c)
![License](https://img.shields.io/badge/license-MIT-1c1a17)

| **4** | **hundreds of 1000** | **7 → 0** |
|:---:|:---:|:---:|
| guarantees silently lost in an official Neo4j example | names duplicated in our race test without a constraint, with zero errors | rejected statements in that example after one generated patch |

![The whole story in one picture: the rejected rule, the property it protected, and the queries that still use it](docs/img/hook-graph.png)

### ▶ See it yourself in 60 seconds

```bash
git clone https://github.com/nurready-cmyk/relate-doctor.git
cd relate-doctor
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m relate_doctor ui
```

Then click **Try the demo shop**. No account, no API key, nothing leaves your computer. No terminal at hand? [Open it in a GitHub Codespace](https://codespaces.new/nurready-cmyk/relate-doctor): it installs everything and starts the app for you.

Created by **Nurlan Dyussembayev** for the [Relate by Neo4j Hackathon 2026](https://relate.devpost.com/) (theme: “Context, Connected”).

> Verified on Python 3.11+ and `relate-db` 1.4.0. Re-checked on **Relate 1.6.0** (released 8 December 2026): the demo shop, the official example, the patch (7 → 0, 4 → 0) and the advice for `llm-graph-builder` give the same results, query by query. 1.5.0 too.

---

## 🎬 Act 1 — The line that disappears

[`neo4j-movies-template`](https://github.com/neo4j-examples/neo4j-movies-template/blob/a283f60d357c4bce5e6c5057f128fc43a023ad2c/setup.cql#L11) declares “`User.username` is unique” in the old syntax. Relate rejects that line. [Registration](https://github.com/neo4j-examples/neo4j-movies-template/blob/a283f60d357c4bce5e6c5057f128fc43a023ad2c/api/models/users.js#L11) still passes planning: it checks that the name is free, then creates the user. After the move, nothing would stop two parallel sign-ups from taking the same name.

The same scan finds lost uniqueness of `User.id` and `Genre.id`, and a lost mandatory property `RATED.rating`. Reproduce: `python scripts/real_world_scan.py --check --project neo4j-movies-template`. *Potential risks found by a narrow check, not proven bugs.*

![The same official example in the local app: 36 plan built, 7 rejected, 20 need review, four guarantees lost](docs/img/real-project.png)

---

## 💥 Act 2 — What it costs

**We tested what is at stake** on local Relate 1.5.0 and 1.6.0 servers: 1000 names, 8 simultaneous `MERGE` writes for each.

| | No constraint | With the constraint |
|---|---|---|
| Names that ended up duplicated (14 runs, our laptop) | **390 to more than 600 of 1000** | **0** |
| Errors returned to the writer | none — the duplicates are silent | `write-write conflict`, safe to retry |
| Two overlapping transactions, one name | 2 nodes | 1 node |

This is expected database behaviour, not a Relate defect; that is why the missing declaration matters. Counts vary with timing; one saved run is in `docs/race-proof.json`. Repeat it with the [Relate server](https://github.com/relatedb/relate/releases/tag/v1.5.0):

```bash
relate serve -d :memory: --http 17474 --auth none
python scripts/race_proof.py
```

---

## 🔧 Act 3 — The fix, written for you

**And it fixes them.** `python -m relate_doctor fix <the example's folder>` writes one patch of planner-accepted rewrites and re-checks it on a temporary copy: rejected 7 → 0, guarantees lost 4 → 0. Apply it with `git apply`. A built plan still does not prove the same results as on Neo4j.

![Migration patch for the official example: rejected 7 to 0, guarantees lost 4 to 0](docs/img/migration-patch.png)

---

## 🧩 Plot twist — you do not even need to migrate

`MERGE (d:Document {fileName: $f})` means “there is one document with this name”. If no constraint says so, the database does not promise it — and [Relate's documentation](vendor/relate-docs/limitations.md) states that concurrent writers are only told apart at commit for *constrained* values.

Relate Doctor lists such keys and a planner-checked constraint for each. Example: in Neo4j Labs' `llm-graph-builder`, [four queries get-or-create a `Document` by `fileName`](https://github.com/neo4j-labs/llm-graph-builder/blob/a728de68d8c75720081816d47b5900a84d93fdcf/backend/src/graphDB_dataAccess.py#L31), and the repository declares a constraint for `__Community__.id` only. This needs no migration: it applies to any Cypher project. *It is advice, not a proven bug: the constraint may be created outside the repository.* It never changes exit codes or the CI gate.

---

## ⭐ Why Relate Doctor is different — and what goes wrong without it

Every Neo4j team that looks at Relate asks one question: **“Will my existing code survive the move, and will it still protect my data?”** Each row below is a risk that team carries into the move, and how Relate Doctor closes it.

| Without it… | Relate Doctor | See it |
|---|---|---|
| 🔬 A query that looks fine to a regex or a code review is rejected by Relate, and you find out in production | **The real Relate planner checks every query.** Queries are only planned (`EXPLAIN`), never executed | `python -m relate_doctor check examples/shop_app` |
| 🕳️ Every query passes its own check, the schema rule behind them is gone, and duplicates arrive silently: hundreds of 1000 in our race test, with zero errors | **Hidden migration risk as one path in a Relate graph:** rejected rule → the property it protected → every query still relying on it | Risk graph in the app, §8 |
| 🔧 A report alone means days of rewriting by hand, and new mistakes in the rewrite | **A migration patch, not just a report:** every planner-accepted rewrite in one `git apply` patch, re-checked on a temporary copy (official Neo4j example: rejected 7 → 0, guarantees lost 4 → 0); your files are never modified | `python -m relate_doctor fix <paths>` |
| 🤖 An AI agent “fixes” a query so that it protects a different property, or quietly changes its logic, and nobody notices | **AI proposes, Relate verifies:** an MCP server where the Relate planner decides; a rewrite that changes the guarantee or the logic is not approved | [MCP for AI agents](#mcp-ai-agents) |
| 🧩 A key the code gets-or-creates with `MERGE` has no uniqueness rule at all, so parallel writes can duplicate it, migration or not | **Rules nobody declared:** each such key, with a planner-checked constraint to add | `[ADVICE]` in the CLI, the result screen |
| 🌐 A tool that needs an install, an account or a key is never tried | **Paste a link to any public GitHub repository** and real Relate (WebAssembly) checks it in your browser tab in seconds | [live page](https://nurready-cmyk.github.io/relate-doctor/demo/live.html) |
| 🚦 A one-time check before the move lets the next risky commit slip in the day after | **A pull-request gate:** a GitHub Action turns red on a rejected query or a hidden risk, with notes on the exact lines, and also when nothing could be checked | [GitHub Actions](#-use-it-as-a-pull-request-gate-github-actions) |
| 🛡️ A tool that runs project code is a risk on code you do not trust, and an empty scan reported as “clean” gives false confidence | **Safe by design:** project code is never imported or run; an unread file or an empty scan is never reported as clean | §10 |
| ⚖️ Numbers nobody can re-check are not trusted | **Reproducible and honest:** exact commit SHAs, saved JSON, one command per claim, and plain limits (no method proves the same results as on Neo4j) | `docs/real-world.json`, `docs/evaluation.md` |

**One tool closes all of these risks, from the first scan to the last pull request.**

---

## ⚡ At a glance

| What the hackathon scores | What this project does | Check it |
|---|---|---|
| **Relate and connected context** | The answers are paths in a Relate graph: *rejected rule → property → queries that still pass*. A per-query check cannot see this | §8 Cypher, risk graph in the app |
| **Functionality** | CLI, local web app, migration patch, GitHub Action, MCP server, live WebAssembly page; 290 tests, CI on Linux, macOS and Windows | `.github/workflows/ci.yml` |
| **Usefulness** | A team moving from Neo4j learns what breaks, what *silently stops being protected*, and gets a patch | official Neo4j example below |
| **Documentation and reproducibility** | Three languages, real screenshots, every number reproducible by one command | §6, `docs/real-world.json` |
| **Creativity** | It checks not only what the code says, but **what the code assumes** | Plot twist and “Why Relate Doctor is different” above |

**Relate capabilities used:** embedded Python (`EXPLAIN` planner gate, in-memory and single-file store, Cypher over the project graph) and WebAssembly in the browser. **Third-party:** `tree-sitter`. **AI tools:** Claude Code, Kiro, ChatGPT (§11). The product itself uses no LLM and no API keys.

---

## For judges — 60 seconds

1. **Run it:** nothing to install — the [live page](https://nurready-cmyk.github.io/relate-doctor/demo/live.html) shows the finding and checks any public GitHub repository (one click for the official Neo4j example); the [Codespace](https://codespaces.new/nurready-cmyk/relate-doctor) runs the full app. Locally: `pip install -r requirements.txt`, then `python -m relate_doctor ui` and click **Try the demo shop**. Or `python3 -m http.server -d docs/demo` and open `http://localhost:8000/live.html`: Relate runs in your browser tab.
2. **Read the result:** 46 plan built / 10 rejected / 3 need review — and the red card: uniqueness of `Order.id` is not established, while 4 queries using that key pass planning.
3. **See the proof:** Risk graph → *Before / after* → **Prove it** (live engine) → **Re-check with fix** (temporary copy; hidden risks 1 → 0, rejections 10 → 9).
4. **Take the fix:** on the result screen, **Build the migration patch** (demo shop: rejections 10 → 7, guarantees lost 1 → 0; what has no automatic rewrite stays listed).

Then, if you want depth: judge-runnable Cypher is in §8, the full report is `docs/demo-report.html`, and the claims table is below §5.

---

## 🤝 Why this matters for Relate — and what comes next

The first thing a Neo4j team does with Relate is bring its existing code. If that move silently drops a rule, the new database gets the blame for something it never did. Relate Doctor turns that moment into a list, a picture and a patch: it lowers the risk of saying yes to Relate.

What I would build next, ideally together with the Relate team:

1. **A first-party migration step** — the same check as a `relate` subcommand, so nobody has to find a separate tool.
2. **More languages** — Java, Go and C# applications, where much of the Neo4j code lives.
3. **A comparison with the running database** — read the constraints that really exist in Neo4j, not only those written in the repository.

If this is useful to you, I would love to work on it with you.

---

![How Relate Doctor works](docs/infographic.en.svg)

---

## Who needs it — and who does not

- **Needs it:** a team moving a Neo4j application to Relate that still carries Neo4j 4-era schema scripts, removed constructs or `apoc.*`/`gds.*` calls; an AI agent writing Cypher for Relate.
- **Needs it less:** code already on current syntax. The planner check and the pull-request gate still apply, but do not expect lost guarantees: Relate accepted every current constraint form we tried.
- **Not yet:** Java, Go, C#, Kotlin, Ruby, PHP and notebooks are not analysed. Files that talk to Neo4j are listed as **not checked** (coverage `PARTIAL`), never passed over silently.
- **Honest shape:** a readiness check for a migration and a gate while it is under way, not a monitoring service.

---

## 🚦 Use it as a pull-request gate (GitHub Actions)

Add to a workflow; the job turns red on a rejected query or a hidden risk, with annotations on the exact lines. It is also red when nothing could be checked. `fail-on: review` makes queries needing review fail too.

```yaml
- uses: actions/checkout@v4
- uses: nurready-cmyk/relate-doctor@main
  with:
    path: .
```

---

## What it looks like

Real screenshots of the local app (`python -m relate_doctor ui`), demo shop.

![Start screen: two receipts with the same order number](docs/img/start.png)

![Risk graph: rejected uniqueness declaration, Order.id, four passed queries](docs/img/risk-graph.png)

![Before / after: old 4.x syntax rejected, modern syntax accepted, engine proof and re-check](docs/img/before-after.png)

*The two receipts on the start screen are an illustration of what can happen without the constraint, not real data.*

---

## 1. The problem

You have an application written against Neo4j — dozens of Cypher queries scattered across Python and JavaScript/TypeScript code, JSON files and `.cypher` scripts. You want to move it to Relate, the embedded graph database. Which queries will work, which will not, and why?

Relate speaks Cypher 25 but does not replicate Neo4j one-to-one: no Graph Data Science library, a single database, removed constructs such as `exists(n.p)` and `size(pattern)`, a different constraint syntax. The engine's error tells you *what* failed, but not *which official decision* defines that behaviour or what to do next.

## 2. The consequences

- Queries are checked one by one, by hand, or discovered at runtime after the migration.
- The dangerous case is not the query that fails loudly. It is the query that **passes** while the schema guarantee it relies on silently disappeared. In our demo project, the uniqueness declaration for `Order.id` is written in the old Neo4j 4.x syntax (Neo4j 5 removed it as well) and is rejected by Relate — while four queries that use `Order.id` as a key pass planning. Migrated as-is, nothing enforces the expected uniqueness, and duplicate values become possible.
- Without links to the official documentation and architecture decisions (ADR), every rejection becomes a research task.

## 3. How the solution addresses it

Relate Doctor checks the supported static Cypher sources of a project (Python, JavaScript, TypeScript, JSON, `.cypher`/`.cql`) against the **real Relate planner** (your queries are only planned with `EXPLAIN`, never executed), classifies each query, links every rejection to the official sources it can prove, and then goes one step further: it puts the project into a Relate graph and asks questions that per-query checks cannot answer — including the hidden-risk question.

What the graph makes possible (each answer is a Cypher query the judge can re-run):

- which single root cause blocks the most queries and how many files it touches;
- which files become fully ready once that cause is fixed;
- which architecture decisions are corroborated by **two** independent paths (the documenting section cites the ADR *and* the ADR names the same error);
- **hidden migration risk:** queries with `PLAN_BUILT` that use a key whose uniqueness declaration was `REJECTED` and has no accepted twin.

What we deliberately do **not** claim: `PLAN_BUILT` means the planner accepted the statement — not that results match Neo4j. Documentation links name the error or document the construct; we never claim they explain the cause (`explains_cause: NOT_ESTABLISHED`). Where no official section exists, the report says so (this is the case for `apoc.*`/`gds.*`).

## 4. What we built

- `python -m relate_doctor check <paths>` — extraction (`.cypher`, `.json`, `.py` via `ast`, JavaScript/TypeScript via `tree-sitter`), dedupe, EXPLAIN gate in a subprocess with timeouts, statuses `PLAN_BUILT` / `REJECTED` / `REVIEW_REQUIRED`, warnings kept separate from status, planner-verified fixes, exit codes 0/10/11 for CI.
- `python -m relate_doctor fix <path>` — a migration patch of planner-accepted rewrites, re-checked on a temporary copy; places where the query is assembled from parts are listed for manual work, never guessed.
- **Hidden migration risk** — the feature described above, with a planner-verified constraint fix and an engine-level proof (in an empty in-memory database: two `CREATE`s with the same value succeed without the constraint; the second one is rejected with it).
- **Undeclared rules** — single-node `MERGE` keys that no constraint protects, answered by Cypher over the graph (`(:Query)-[:GETS_OR_CREATES]->(:MergeKey)` with no `DECLARES_KEY`), with a planner-checked `CREATE CONSTRAINT` to consider.
- **A persistent Relate knowledge graph** (`store/relate_doctor.rl`, one file): 674 ADR nodes, 172 documentation sections, 44 error kinds, plus the analysed project itself (files, queries, blockers, constraints, key usages).
- **A self-contained HTML report** (`docs/demo-report.html`, no network, no libraries): headline, the hidden-risk path (clickable), top-3 actions, migration map, all queries.
- **An MCP server for AI agents** (`python -m relate_doctor serve-mcp`): four tools over stdio: `check_cypher`, `check_project_risks`, `verify_rewrite` (the AI proposes a rewrite, the Relate planner decides, and a declaration must keep the same guarantee) and `migration_patch` (planner-verified patch, re-checked on a copy, project untouched). Hand-rolled JSON-RPC 2.0 with zero dependencies — the same engineering choice Relate itself made for its own MCP surface (“the tool surface is small enough that an external MCP SDK would only add dependency weight”, `docs/api/mcp/description.md`, ADR-0232 §4). Unlike the official `relate serve --mcp` (which *runs* Cypher against a store via `get_schema` / `read_cypher` / `write_cypher`), our server never executes queries — it plans them and reports risks. The two are complementary.
- **A local web app** (`python -m relate_doctor ui`, standard library only, 127.0.0.1 only): one click to the demo, real-stage progress, the headline result, an interactive risk graph drawn only from the store, before/after fix with a live engine proof and a re-check on a temporary copy, all queries with filters, and report downloads.
- **A no-install static demo** (`docs/demo/index.html`): the same screens replaying data recorded from a real run, clearly marked as recorded. `tests/test_static_demo.py` re-verifies the recording against the live engine.
- **A live page** (`docs/demo/live.html`, needs http, e.g. `python3 -m http.server -d docs/demo`): Relate itself (WebAssembly) in your browser tab builds the demo's key graph and answers the hidden-risk Cypher; you can edit the uniqueness declaration and watch the answer change, or paste your own query. Your text is only planned with EXPLAIN; nothing leaves the tab. Which query uses which key comes from the Python tool's recorded run.

## 5. Did we meet the organisers' requirements?

| Requirement | Status | Where to verify |
|---|---|---|
| Meaningful use of Relate | ✅ done | EXPLAIN gate, persistent graph store, Cypher over the graph — see §6–§8 |
| Public repository with the `relate` topic | ✅ done | public, topics `relate` and `relate-neo4j-hackathon` |
| Persistent store the judge can open | ✅ done | `store/relate_doctor.rl` — open with `relate.Database("store/relate_doctor.rl", read_only=True)` |
| Working code with Relate really running | ✅ done | `pip install -r requirements.txt`, then §6; 290 tests pass |
| README with setup | ✅ done | this file, §6 |
| Working demo link | ✅ done | [live page](https://nurready-cmyk.github.io/relate-doctor/demo/live.html), Relate running in your browser |
| Demo video 1–2 minutes | ✅ [https://youtu.be/JuQEoV9zSPI](https://youtu.be/JuQEoV9zSPI) | script: `docs/video-script.md` |
| AI usage disclosure | ✅ done | §11 |

Fit to the judging criteria is summarised in **At a glance** at the top (self-assessment, no scores).

## Claims a judge can verify

| Claim | Verify with |
|---|---|
| Your queries are planned by the real Relate engine, never executed (only the separate in-memory proof runs its own generated `CREATE` statements) | `python -m relate_doctor check examples/shop_app --json --out report.json`; the engine facts are pinned in `tests/test_hidden_risk.py` |
| Hidden risk: `Order.id` rejected declaration + 4 dependent queries | the Cypher in §8 against `store/relate_doctor.rl` (returns 4 rows) |
| The fix is planner-verified and engine-proven | UI button **Prove it**, or `pytest tests/test_hidden_risk.py` |
| Re-check on a copy removes the risk (1 → 0, rejections 10 → 9) | UI button **Re-check with fix**, or `pytest tests/test_web_server.py` |
| The recorded demo is not staged | `pytest tests/test_static_demo.py` — compares it to a fresh run |
| 290 tests pass | `pip install -r requirements-dev.txt && pytest` |

## Questions a judge might ask

- **Why a graph and not a table?** Honestly: some answers (counts per blocker) are computable without a graph. The graph earns its place where paths matter — the hidden-risk query joins a rejected declaration through a property to passed queries with a `NOT EXISTS` check for an accepted twin, and the corroborated-decision query closes a two-path loop between documentation sections and ADRs. Both are in §8, ready to run.
- **What does the tool NOT check?** Result equivalence with Neo4j (EXPLAIN plans, never executes), the content of dynamic queries, queries hidden behind query builders or OGMs, and guarantees no visible query relies on. The hidden-risk check covers uniqueness (single and composite), node keys and mandatory properties.
- **How is this different from running EXPLAIN yourself?** Per query, it isn't — the engine does the judging. The value is the cross-artifact analysis (schema declarations vs. queries), links to official documentation, planner-verified fixes, and the packaging (HTML report, MCP server, web app).
- **Does it need an LLM or API keys?** No. The product uses no language models.
- **Does it need a login?** No. It runs on your machine; the web app listens on `127.0.0.1` only and protects its actions with a per-session token. The browser page sends nothing anywhere.
- **Relate 1.6 `relate pull` copies uniqueness constraints from a live Neo4j 5.x. Is this still needed?** Yes, for the schema that lives in code: setup scripts the application runs on a fresh store, test fixtures, new environments, and projects still on 4.x syntax. `pull` copies what the live database already enforces; Relate Doctor checks what your repository declares and what your queries rely on.

## 6. Setup and run

Requires Python 3.11+ (verified on 3.13.11). No API keys: the tool uses no LLMs.

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt     # relate-db==1.4.0
```

Or install it as a command (from a clone: `pip install .`):

```bash
pip install git+https://github.com/nurready-cmyk/relate-doctor.git
```

then `relate-doctor ui` or `relate-doctor check <paths>`.

Check the demo project (an online-shop app we wrote for demonstration — not a real project):

```bash
python -m relate_doctor check examples/shop_app
```

Real output on Relate 1.4.0 (pinned by tests): 7 files, 58 static queries (56 unique), 3 dynamic unresolved, 1 non-Cypher skipped → **PLAN_BUILT 46 | REJECTED 10 | REVIEW_REQUIRED 3**, 3 fixes proposed and accepted by the planner, and:

```
[AT_RISK] hidden migration risk: uniqueness of Order.id is not established
   rejected declaration: examples/shop_app/cypher/schema.cypher:4
   depends on it (CREATE): examples/shop_app/app/orders.py:6
   depends on it (MATCH): examples/shop_app/app/orders.py:17
   depends on it (MATCH): examples/shop_app/app/orders.py:30
   depends on it (MERGE): examples/shop_app/app/orders.py:51
   fix [PLAN_BUILT]: CREATE CONSTRAINT order_id IF NOT EXISTS FOR (n:Order) REQUIRE n.id IS UNIQUE
   engine proof: without constraint 2 nodes with the same Order.id value after two CREATE statements; with constraint second CREATE rejected: ConstraintVerificationFailed
```

HTML report and JSON:

```bash
python -m relate_doctor check examples/shop_app --html report.html --json --out report.json
```

The local web application (demo in one click, no accounts, no CDN, 127.0.0.1 only):

```bash
python -m relate_doctor ui
```

Exit codes: `0` all plans built · `10` rejections present · `11` reviews needed (no rejections) · `1` tool error.

MCP server (configuration block for an MCP client):

```json
{
  "mcpServers": {
    "relate-doctor": {
      "command": "/path/to/.venv/bin/python",
      "args": ["-m", "relate_doctor", "serve-mcp"],
      "cwd": "/path/to/relate-doctor"
    }
  }
}
```

<a id="mcp-ai-agents"></a>**AI proposes, Relate verifies.** The server tells the agent to call `verify_rewrite` before it suggests any rewrite. On the official Neo4j example (real output):

```text
verify_rewrite  original:  CREATE CONSTRAINT ON (n:User) ASSERT n.username IS UNIQUE
                rewritten: CREATE CONSTRAINT FOR (u:User) REQUIRE u.name IS UNIQUE
  -> GUARANTEE_CHANGED   (User.username -> User.name)
verify_rewrite  rewritten: CREATE CONSTRAINT user_username IF NOT EXISTS FOR (n:User) REQUIRE n.username IS UNIQUE
  -> REWRITE_ACCEPTED    (same guarantee, plan built)
```

The plausible-looking first rewrite builds a plan, yet it would protect `name` instead of `username`; only the second keeps the guarantee. `migration_patch` on the same project returns the 7 rewrites for `setup.cql`, re-checked on a copy: rejected 7 → 0, lost guarantees 4 → 0, files untouched.

Rebuild the graph store (also refreshes the demo project's migration map inside it):

```bash
python -m relate_doctor build-store
```

Tests (290 pass with Node.js and `jsdom`, which the browser tests need; without them those tests are reported as skipped):

```bash
pip install -r requirements-dev.txt
pytest
```

The offline saved-evidence test always runs. One fresh public-repository rerun test is skipped unless `RELATE_DOCTOR_REAL_WORLD_CHECKOUTS` points to the local pinned checkouts.

### Continuous integration

`.github/workflows/ci.yml` installs the pinned dependencies, runs the test suite, and runs the demo project check. The workflow explicitly fails unless that check returns the documented exit code `10` (rejections present). The CI badge at the top shows the latest run. A second job runs the same suite every day on the newest `relate-db` from PyPI, so a Relate release that changes a verdict is caught before a user meets it.

## 7. How it uses Relate

- **Mode:** `in memory` for query checks (`relate.Database(":memory:")` — a check must not change anything persistent) and **single file** for the knowledge graph (`store/relate_doctor.rl`; checks build a temporary copy in the git-ignored `.cache/`, so `check` never modifies tracked files).
- **Why this mode:** the embedded model means zero infrastructure for the judge — the store is one file in the repository, opened directly with `relate.Database`.
- **What the graph models:** the user's project — `(:File)-[:CONTAINS]->(:Query)-[:BLOCKED_BY]->(:Blocker)-[:RAISES]->(:ErrorKind)`, `(:Query)-[:DECLARES]->(:Constraint)-[:ON]->(:Property)`, `(:Query)-[:USES_KEY {how, line}]->(:Property)`, `(:Query)-[:DECLARES]->(:Guarantee)<-[:RELIES_ON]-(:Query)`, `(:Query)-[:GETS_OR_CREATES]->(:MergeKey)<-[:DECLARES_KEY]-(:Query)`; the official knowledge — `(:Blocker)-[:DOCUMENTED_IN]->(:DocSection)-[:CITES]->(:Adr)`, `(:Adr)-[:SUPERSEDES|REFERENCES]->(:Adr)`, `(:DocSection)-[:NAMES|NAMES_CONSTRUCT]->(:ErrorKind)`.
- **What of Relate is used:** `EXPLAIN` with structured plans and notifications via the Python API, engine error fields (`gql_status`, `kind`, `stage`), uniqueness constraints (`FOR … REQUIRE … IS UNIQUE`, verified against the engine), a persistent single-file store, parameterized Cypher with variable-length traversals (`SUPERSEDES*0..`).

## 8. Cypher a judge can run

Open the store: `relate.Database("store/relate_doctor.rl", read_only=True)` (or the CLI).

The hidden-risk query — the heart of the project:

```cypher
MATCH (f:File)-[:CONTAINS]->(s:Query {status:'REJECTED'})-[:DECLARES]->(:Constraint)-[:ON]->(p:Property)
MATCH (q:Query {status:'PLAN_BUILT'})-[u:USES_KEY]->(p)
WHERE NOT EXISTS { (p)<-[:ON]-(:Constraint)<-[:DECLARES]-(:Query {status:'PLAN_BUILT'}) }
RETURN f.path, s.text, p.label, p.name, q.text, u.how
```

Which root cause blocks the most queries:

```cypher
MATCH (b:Blocker)<-[:BLOCKED_BY]-(q:Query)<-[:CONTAINS]-(f:File)
RETURN b.name AS blocker, count(DISTINCT q) AS queries, count(DISTINCT f) AS files
ORDER BY queries DESC, blocker
```

Decisions corroborated by two independent paths:

```cypher
MATCH (a:Adr)<-[:CITES]-(:DocSection)<-[:DOCUMENTED_IN]-(b:Blocker)-[:RAISES]->(e:ErrorKind)<-[:MENTIONS]-(a)
WITH a, b ORDER BY b.name
RETURN a.name AS adr, collect(DISTINCT b.name) AS blockers
```

Which doc sections name an error and which ADRs they cite:

```cypher
MATCH (e:ErrorKind {name: 'TraversalDepthExceeded'})<-[:NAMES]-(d:DocSection)-[:CITES]->(a:Adr)
RETURN d.file, d.heading, a.name
```

## 9. Where the data lives

| Path | What it is |
|---|---|
| `store/relate_doctor.rl` | persistent Relate graph (one file): knowledge graph + the demo project's migration map; rebuild with `python -m relate_doctor build-store` |
| `vendor/relate-docs/` | unchanged copies of public Relate docs (Apache-2.0); source and commit in `vendor/relate-docs/SOURCE.txt` |
| `examples/shop_app/` | demo project (7 files: Python, `.cypher`, JSON) |
| `examples/neo4j_app/` | a second sample input (3 files, 13 static queries → PLAN_BUILT 7 / REJECTED 6 / REVIEW_REQUIRED 1) |
| `docs/demo-report.html` | the demo project's HTML report — opens without any installation |
| `docs/demo/` | the no-install recorded web demo (open `index.html`) |
| `relate_doctor/` | source code |
| `tests/` | 290 tests |

Reproducible planner-only scans of four pinned public repositories are recorded in [the real-world manifest](docs/real-world.json), including URLs, exact commit SHAs, commands, the Relate version and compact saved JSON. The script clones outside this project, never imports or runs target code, and sends extracted target queries only through `EXPLAIN`. Findings are recorded as-is and do not prove application incompatibility.

## 10. Known limitations

- Only supported sources are scanned: Python, JavaScript, TypeScript, JSON and `.cypher`/`.cql` files. Java, Go, C#, other languages and notebooks are not read yet: a file that talks to Neo4j is reported as not checked and coverage becomes `PARTIAL`, as it does for unreadable files and links that leave the project. The web app unpacks only source files (up to 50 MB of zip and 2000 source files). In JavaScript/TypeScript only strings passed directly to `.run`, `.query`, `.execute` or `.executeQuery` are planned (constants, `+` and `[…].join()` of constants are followed); anything else is reported for review, a file the parser cannot read completely is reported as a whole, and `node_modules`, `dist`, `build` and minified files are skipped. An empty scan is never reported as clean: a missing path is an error, a project with no supported files or no recognised queries is reported as incomplete coverage (exit code 11).
- The hidden-risk finding means: a rejected uniqueness declaration exists for a label and property, and an accepted query uses that same key. It does not prove the business logic depends on uniqueness; it marks a potential risk to review. Key usages the analysis cannot resolve are listed under review, not dropped.
- The demo's rejected declaration is a Neo4j 4.x form that Neo4j 5 also removed, so the risk concerns projects that still carry such schema scripts. On `relate-db` 1.4.0 we also tried nine current-syntax constraint forms (single and composite uniqueness, node key, key, not-null, property type, relationship uniqueness); all were accepted. One exception: `OPTIONS {indexProvider: …}` is rejected.
- `EXPLAIN` does not see errors that only appear at execution time; `PLAN_BUILT` never claims result equivalence with Neo4j.
- Hidden-risk extraction is deliberately narrow. Uniqueness: single-property declarations, with usages `(v:Label {prop: …})` in MATCH/MERGE/CREATE and `v.prop` in WHERE/SET. Node keys, composite uniqueness and mandatory properties: a query counts only if it visibly uses all the declared properties; relationship properties are followed through an unambiguous type. Dynamic queries → `REVIEW_REQUIRED`. A label alone is never a risk.
- Only static query strings are analysed; dynamic queries are reported, never guessed.
- Fixes are verified by the planner only; behaviour preservation is not checked.
- On an empty database, schema-dependent warnings (unknown labels, missing indexes) are noisy by nature.
- Results on small query sets (tens of queries) are not statistics about real-world projects.
- Undeclared rules: only a `MERGE` of one node with a literal property map is read, and only constraints written in the files that were read are seen (not those created by hand in the database or by an object mapper). Adding a suggested constraint fails if the data already holds duplicates.

## 11. AI usage disclosure

Per the hackathon rules (AI-assisted development):

- **Tools used:** AI coding assistants — Claude Code (Anthropic): code, tests, documentation drafts; Kiro: further development (hidden-risk feature, MCP server, HTML report, this README); ChatGPT (OpenAI): critical review of ideas and plans.
- **What the author did:** chose the concept, made the architecture decisions, defined the honesty requirements (statuses, limitation wording), verified results against the real engine, and is responsible for the final project.
- **The product itself uses no LLMs** and needs no API keys.

## 12. License and third-party materials

Project code is under the **MIT** license (see `LICENSE`). `vendor/relate-docs/` contains materials from the Relate project (Apache-2.0), copied unchanged for reproducibility. The Relate name and marks are used only to identify the product this tool works with; this project is not a Neo4j product and is not endorsed by Neo4j. The WebAssembly build of Relate in `third_party/relate-wasm/` is Apache-2.0 (see its `NOTICE.md`). The JavaScript/TypeScript parser `tree-sitter` and its grammars are installed from PyPI (MIT).
