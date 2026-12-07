# Demo video script — Relate Doctor (1 minute 50 seconds)

Title for YouTube: **Relate Doctor: will your Neo4j queries survive the move to Relate?**

The story: a real sign-up flow in an official Neo4j example, not our own demo. Screen recording at 1440×900 or 1920×1080, browser zoom large enough to read on a phone. Voice-over, or no voice and the subtitles from [`video-subtitles.srt`](video-subtitles.srt). No third-party music.

## Prepare before recording

Make the zip of the example on the Desktop (two folders with documentation and images are left out because the app accepts uploads up to 10 MB):

```bash
git clone https://github.com/neo4j-examples/neo4j-movies-template.git ~/Desktop/neo4j-movies-template
```

```bash
git -C ~/Desktop/neo4j-movies-template checkout a283f60d357c4bce5e6c5057f128fc43a023ad2c
```

```bash
git -C ~/Desktop/neo4j-movies-template archive -o ../movies.zip HEAD -- . ':(exclude)adoc' ':(exclude)img'
```

Start the app (`http://127.0.0.1:8620`). Run this and the next command in the project folder with its virtual environment on:

```bash
source .venv/bin/activate
```

```bash
python -m relate_doctor ui
```

In a second terminal (activate the environment there too), the live page (`http://localhost:8000/live.html`):

```bash
python -m http.server -d docs/demo
```

Open the two GitHub links below in browser tabs. Do one silent run through every click first.

---

## 0:00–0:14 — The hook

**On screen:** `api/models/users.js`, lines 10–17, of the official example ([open on GitHub](https://github.com/neo4j-examples/neo4j-movies-template/blob/a283f60d357c4bce5e6c5057f128fc43a023ad2c/api/models/users.js#L10-L17)). Zoom in so the code is readable on a phone. Move the cursor from `MATCH` to `CREATE`.

**Say:**
> This is the sign-up code of an official Neo4j example. It checks that the username is free, then creates the user. One schema line stops two people from getting the same name.

---

## 0:14–0:25 — The silent loss

**On screen:** `setup.cql`, line 11 ([open on GitHub](https://github.com/neo4j-examples/neo4j-movies-template/blob/a283f60d357c4bce5e6c5057f128fc43a023ad2c/setup.cql#L11)). Highlight the line.

**Say:**
> Here is that line. It is written in old Neo4j 4 syntax, and Relate rejects it. The sign-up code still passes. Nothing warns you.

---

## 0:25–0:42 — The whole project

**On screen:** The app's start screen → **Check my project (.zip)** → choose `movies.zip`. The result: 36 / 7 / 20 and the headline “4 guarantees quietly went missing”.

**Say:**
> Relate Doctor checks the whole project with the real Relate planner. Your queries are never executed. 36 build a plan, 7 are rejected, 20 need a human. And four guarantees quietly went missing.

---

## 0:42–1:03 — The connection

**On screen:** Click **User.username** on the red card → **See the graph**. Then open **Show the Cypher**.

**Say:**
> Take the username. A query-by-query check cannot see this: the rejected rule, the property it protected, and the queries that still use it, in JavaScript and in Python. This is a Relate graph, and this is the Cypher that drew it.

---

## 1:03–1:26 — Proof and fix

**On screen:** **Before/after** tab → **Prove it** → **Re-check with fix**. End on “Rejected: 7 → 6 · hidden risks: 3 → 2”.

**Say:**
> Here is the modern rule, accepted by the planner. Prove it runs on an empty in-memory database. Without the rule, two users get the same name. With it, the second one is refused. Re-check applies the fix to a temporary copy: three risks become two.

---

## 1:26–1:37 — Where it runs

**On screen:** First the README section “Use it as a pull-request gate” (the YAML), then the live page `http://localhost:8000/live.html`.

**Say:**
> The same check runs as a GitHub Action that blocks a pull request. And on this page, Relate itself runs in your browser tab.

---

## 1:37–1:50 — Honest limits

**On screen:** Back to the result screen, with “plan built ≠ same results as Neo4j” visible.

**Say:**
> One honest limit: a built plan does not prove the same results as Neo4j. And these are potential risks, not proven bugs. Relate Doctor: will your queries survive the move, and will they still be safe?

---

## Rules while recording

- Say “potential risks”, never “bugs we found in Neo4j's example”.
- The old syntax was removed in Neo4j 5 as well; do not present it as a Relate-only incompatibility.
- If a number on screen differs from the script, stop and re-check; do not talk over it.
