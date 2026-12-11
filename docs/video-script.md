# Demo video script — Relate Doctor (about 1 minute 50 seconds)

Title for YouTube: **Relate Doctor: will your Neo4j queries survive the move to Relate?**

A slideshow with one live demo. Eleven slides carry the whole story in large text and infographics; one slide hands over to the live page, where the official Neo4j example is checked in the browser with one click. No terminal, no install. Voice-over reads the slide text; the video also works without voice, with the text on screen. No third-party music. Under 2 minutes, viewable without a login.

Every number is from the project: the race range from our runs on a Relate server, the live-page result of `neo4j-examples/neo4j-movies-template` at commit `a283f60`, and the CLI's migration patch on the same commit.

| # | Slide | Spoken |
|---|---|---|
| 1 | Hundreds of duplicate users. **Zero errors.** | Hundreds of duplicate users. Zero errors. |
| 2 | Sign-up code from `api/models/users.js`: `MATCH` the name, then `CREATE` the user | An official Neo4j example. Sign-up checks that the name is free. Then it creates the user. |
| 3 | `setup.cql` line 11, stamped **REJECTED BY RELATE** | One rule keeps names unique. It is old syntax. Relate rejects it. The sign-up still works. Nobody tells you. |
| 4 | Race bars: without the rule hundreds duplicated (390 to 656 of 1000 in our runs), 0 errors; with the rule 0 | We tested it on a real Relate server. Without the rule: hundreds of duplicates, and zero errors. With the rule: zero. |
| 5 | Three steps: paste a GitHub link → the real Relate planner in your browser → risks and fixes | Relate Doctor finds it first. Paste a GitHub link. You get the risks and the fixes in seconds. |
| 6 | **Live demo** → switch to <https://nurready-cmyk.github.io/relate-doctor/demo/live.html>, click **Official Neo4j example: neo4j-movies-template**, scroll to **AT RISK: User.username** | Let me show you. — One click. Seven lines rejected. Three keys without protection. And a fix that Relate accepts. |
| 7 | The Relate graph path: rejected rule `setup.cql:11` → `User.username` ← `CREATE users.js:17`, `MATCH users.js:46` | One path in a Relate graph shows the whole problem. |
| 8 | One patch: rejected **7 → 0**, lost guarantees **4 → 0** | One patch fixes it. Rejected: seven to zero. Lost guarantees: four to zero. |
| 9 | AI agents: `REQUIRE u.name IS UNIQUE` → WRONG KEY · CAUGHT; `REQUIRE n.username IS UNIQUE` → SAME RULE · ACCEPTED | It works with AI agents. The AI suggests a fix. Relate checks it. A wrong fix is caught. |
| 10 | Neo4j Labs `llm-graph-builder`: `Document.fileName`, 4 MERGE queries, no constraint found | It also finds rules that nobody wrote. |
| 11 | Only planned, never run · the page address · Relate Doctor | Your queries are only planned. Never run. Try it on your repository. Relate Doctor. |

## Rules

- Say “potential risks”, never “bugs we found in Neo4j's examples”.
- The old syntax was removed in Neo4j 5 as well; it is not a Relate-only incompatibility.
- Duplicates without a constraint are normal database behaviour, not a Relate defect.
- Before recording, open the live page once and wait for “Engine ready”, so the demo starts in under a second.
