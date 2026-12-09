# Demo video script — Relate Doctor (1 minute 52 seconds)

Title for YouTube: **Relate Doctor: will your Neo4j queries survive the move to Relate?**

The story: a real sign-up flow in an official Neo4j example, then proof of what is at stake. Screen recording at 1440×900 or 1920×1080, browser zoom and terminal font large enough to read on a phone. Voice-over, or no voice and the subtitles from [`video-subtitles.srt`](video-subtitles.srt). No third-party music. The video must stay under 2 minutes and be viewable without a login.

## Prepare before recording

**1. The official example, zipped on the Desktop**

```bash
git clone https://github.com/neo4j-examples/neo4j-movies-template.git ~/Desktop/neo4j-movies-template
```

```bash
git -C ~/Desktop/neo4j-movies-template checkout a283f60d357c4bce5e6c5057f128fc43a023ad2c
```

```bash
git -C ~/Desktop/neo4j-movies-template archive -o ../movies.zip HEAD
```

**2. The second project (for the undeclared rule)**

```bash
git clone https://github.com/neo4j-labs/llm-graph-builder.git ~/Desktop/llm-graph-builder
```

```bash
git -C ~/Desktop/llm-graph-builder checkout a728de68d8c75720081816d47b5900a84d93fdcf
```

**3. The official Relate server, macOS on Apple silicon (for the race)**

```bash
gh release download v1.5.0 -R relatedb/relate -p relate-darwin-arm64 -D ~/Desktop
```

```bash
chmod +x ~/Desktop/relate-darwin-arm64
```

**4. Three terminals, all in the project folder with the environment on**

```bash
source .venv/bin/activate
```

Terminal 1, the app (`http://127.0.0.1:8620`):

```bash
python -m relate_doctor ui
```

Terminal 2, the server for the race (restart it before every take):

```bash
~/Desktop/relate-darwin-arm64 serve -d :memory: --http 17474 --auth none
```

Terminal 3 is where you type on camera. Open the two GitHub links of the first two scenes in browser tabs. Do one silent run through every step first.

---

## 0:00–0:13 — The hook

**On screen:** `api/models/users.js`, lines 10–17 ([open on GitHub](https://github.com/neo4j-examples/neo4j-movies-template/blob/a283f60d357c4bce5e6c5057f128fc43a023ad2c/api/models/users.js#L10-L17)). Move the cursor from `MATCH` to `CREATE`.

**Say:**
> This is sign-up code from an official Neo4j example. It checks that the username is free, then creates the user. One schema line keeps two people from sharing a name.

---

## 0:13–0:22 — The silent loss

**On screen:** `setup.cql`, line 11 ([open on GitHub](https://github.com/neo4j-examples/neo4j-movies-template/blob/a283f60d357c4bce5e6c5057f128fc43a023ad2c/setup.cql#L11)). Highlight the line.

**Say:**
> That line uses old Neo4j 4 syntax. Relate rejects it, the sign-up code still passes, and nothing warns you.

---

## 0:22–0:37 — The whole project

**On screen:** App start screen → **Check my project (.zip)** → `movies.zip`. Result: 36 / 7 / 20 and “4 guarantees quietly went missing”.

**Say:**
> Relate Doctor checks the whole project with the real Relate planner, without running your queries. Thirty-six build a plan, seven are rejected, twenty need a human. And four guarantees quietly went missing.

---

## 0:37–0:52 — The connection

**On screen:** Click **User.username** on the red card → **See the graph**. Then **Show the Cypher**.

**Say:**
> A query-by-query check cannot see this. In a Relate graph it is one path: the rejected rule, the property it protected, and four queries still using it, in six places, in JavaScript and Python.

---

## 0:52–1:03 — The fix

**On screen:** **Summary** tab → **Build the migration patch**. Hold on “Rejected: 7 → 0 · guarantees lost: 4 → 0”.

**Say:**
> Then it fixes them. One patch, checked again on a copy: seven rejections to zero, four lost guarantees to zero. Your files stay untouched.

---

## 1:03–1:24 — What is at stake

**On screen:** Terminal 3. Run the script, wait about five seconds, hold on the last two lines.

```bash
python scripts/race_proof.py
```

**Say:**
> What does a missing rule cost? A thousand names, eight simultaneous get-or-create writes each, on a Relate server. Without the constraint, more than six hundred names are duplicated, and not one write fails. With it, zero.

---

## 1:24–1:38 — Rules nobody declared

**On screen:** Terminal 3. Hold on the `[ADVICE]` lines.

```bash
python -m relate_doctor check ~/Desktop/llm-graph-builder/backend
```

**Say:**
> It also finds rules nobody declared. This Neo4j Labs project gets or creates documents by file name, and I found no constraint for that in the repository.

---

## 1:38–1:52 — Honest limits

**On screen:** The README section “Use it as a pull-request gate”, then the app's result screen with “plan built ≠ same results as Neo4j” visible.

**Say:**
> It also runs as a GitHub Action. A built plan does not prove the same results as Neo4j. Relate Doctor: will your queries survive the move, and will they still be safe?

---

## Rules while recording

- Say “potential risks”, never “bugs we found in Neo4j's examples”.
- The old syntax was removed in Neo4j 5 as well; do not present it as a Relate-only incompatibility.
- Duplicates without a constraint are normal database behaviour; do not present them as a Relate defect.
- The race numbers differ on every run. If the first line shows 600 or fewer, restart the server and record again, or say the number you see.
- If any other number on screen differs from the script, stop and re-check; do not talk over it.
