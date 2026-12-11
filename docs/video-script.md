# Demo video script — Relate Doctor (1 minute 53 seconds)

Title for YouTube: **Relate Doctor: will your Neo4j queries survive the move to Relate?**

The story: a real sign-up flow in an official Neo4j example, then the same project checked live in a browser tab from its GitHub link, then the full app, the fix and the proof of what is at stake. Screen recording at 1440×900 or 1920×1080, browser zoom and terminal font large enough to read on a phone. Voice-over, or no voice and the subtitles from [`video-subtitles.srt`](video-subtitles.srt). No third-party music. The video must stay under 2 minutes and be viewable without a login.

## Prepare before recording

**1. The live page, opened once before recording**

Open <https://nurready-cmyk.github.io/relate-doctor/demo/live.html> and wait for “Engine ready”. The engine (7 MB) is then cached, so on camera it loads in under a second. Reload the page before every take.

**2. The official example, zipped on the Desktop (for the full app)**

```bash
git clone https://github.com/neo4j-examples/neo4j-movies-template.git ~/Desktop/neo4j-movies-template
```

```bash
git -C ~/Desktop/neo4j-movies-template checkout a283f60d357c4bce5e6c5057f128fc43a023ad2c
```

```bash
git -C ~/Desktop/neo4j-movies-template archive -o ../movies.zip HEAD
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

Terminal 3 is where you type on camera.

**5. Browser tabs, in this order:** the two GitHub links of the first two scenes, the live page, the app. Do one silent run through every step first.

---

## 0:00–0:12 — The hook

**On screen:** `api/models/users.js`, lines 10–17 ([open on GitHub](https://github.com/neo4j-examples/neo4j-movies-template/blob/a283f60d357c4bce5e6c5057f128fc43a023ad2c/api/models/users.js#L10-L17)). Move the cursor from `MATCH` to `CREATE`.

**Say:**
> This is sign-up code from an official Neo4j example. It checks that the username is free, then creates the user. One schema line keeps two people from sharing a name.

---

## 0:12–0:20 — The silent loss

**On screen:** `setup.cql`, line 11 ([open on GitHub](https://github.com/neo4j-examples/neo4j-movies-template/blob/a283f60d357c4bce5e6c5057f128fc43a023ad2c/setup.cql#L11)). Highlight the line.

**Say:**
> That line uses old Neo4j 4 syntax. Relate rejects it, the sign-up code still passes, and nothing warns you.

---

## 0:20–0:40 — Any repository, checked in the browser

**On screen:** The live page, section **2. Check your own project**. Click **Official Neo4j example: neo4j-movies-template** (it fills in the pinned link and starts). About six seconds later the result appears: “23 plan built · 7 rejected · 0 need review”. Scroll to the red card **AT RISK: User.username**: the rejected line `setup.cql`, the property, the two queries in `users.js`, and “Replace it with (planned by Relate just now: PLAN_BUILT)”.

Use the button, not a typed link: the button is pinned to the commit used everywhere in this script, a typed link reads the repository as it is today.

**Say:**
> Now the same repository, from its GitHub link, in Relate Doctor's live page. The real Relate planner, compiled to WebAssembly, runs right in this browser tab. No install, no server. Seconds later: seven rejected statements, and three keys the code still uses that lost their uniqueness rule. Each with a fix Relate has just accepted.

---

## 0:40–1:00 — The graph and the fix

**On screen:** The app (`http://127.0.0.1:8620`) → **Check my project (.zip)** → `movies.zip`. Result: 36 / 7 / 20 and “4 guarantees quietly went missing”. Click **User.username** on the red card → **See the graph**. Then the **Summary** tab → **Build the migration patch**. Hold on “Rejected: 7 → 0 · guarantees lost: 4 → 0”.

**Say:**
> The full app goes deeper. It stores the project as a Relate graph: the rejected rule, the property it protected, and every query still using it, in JavaScript and Python. Then one patch, checked again on a copy: seven rejections to zero, four lost guarantees to zero.

---

## 1:00–1:20 — What is at stake

**On screen:** Terminal 3. Run the script, wait about five seconds, hold on the last two lines.

```bash
python scripts/race_proof.py
```

**Say:**
> What does a missing rule cost? A thousand names, eight simultaneous get-or-create writes each, on a Relate server. Without the constraint, more than six hundred names are duplicated, and not one write fails. With it, zero.

---

## 1:20–1:35 — Rules nobody declared

**On screen:** Back to the live page. Click **Neo4j Labs: llm-graph-builder**. About eight seconds later, scroll to **UNDECLARED RULES (3)** and hold on **Document.fileName — 4 MERGE queries** and “Declare it (planned by Relate just now: PLAN_BUILT)”.

**Say:**
> It also finds rules nobody declared. In this Neo4j Labs project the code gets or creates documents by file name, but I found no constraint for that in the repository.

---

## 1:35–1:53 — Honest limits

**On screen:** The fineprint under the live page's repository box (“on larger projects the two can differ by a few queries”), then the page address in large text: `nurready-cmyk.github.io/relate-doctor`.

**Say:**
> A built plan does not prove the same results as Neo4j, and the page says so. Try it on your own repository: the link is below. Relate Doctor: will your queries survive the move, and will they still be safe?

---

## Rules while recording

- Say “potential risks”, never “bugs we found in Neo4j's examples”.
- The old syntax was removed in Neo4j 5 as well; do not present it as a Relate-only incompatibility.
- Duplicates without a constraint are normal database behaviour; do not present them as a Relate defect.
- The browser shows three lost uniqueness keys; the full app counts four lost guarantees, because it also checks the rejected mandatory-property rule on `RATED.rating`, which the browser does not check. Both are right; say each number only over its own screen.
- The race numbers differ on every run. If the first line shows 600 or fewer, restart the server and record again, or say the number you see.
- The waits in the browser (about 6 and 8 seconds) may be cut in editing; do not speed up the result itself.
- If any other number on screen differs from the script, stop and re-check; do not talk over it.
