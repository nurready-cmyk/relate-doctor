# Demo video script — Relate Doctor (1 minute 54 seconds)

Title for YouTube: **Relate Doctor: will your Neo4j queries survive the move to Relate?**

The story, in the order a buyer needs it: the cost first (hundreds of duplicate users, no error), then why it happens, then the moment of relief (one link, six seconds, a fix), then the depth that makes it credible, the proof, and a clear call to action. Short sentences, one idea per sentence, a pause after every number. Screen recording at 1440×900 or 1920×1080, browser zoom and terminal font large enough to read on a phone. Voice-over, or no voice and the subtitles from [`video-subtitles.srt`](video-subtitles.srt). No third-party music. The video must stay under 2 minutes and be viewable without a login.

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

Terminal 3 is where you type on camera. **Record the race scene first:** its last two lines are also the opening shot.

**5. Browser tabs, in this order:** the two GitHub links of the first two scenes, the live page, the app. Do one silent run through every step first.

---

## 0:00–0:08 — Cold open: the cost

**On screen:** Black for half a second, then Terminal 3 zoomed in on the last two lines of the race (recorded first, see above): “Without the constraint: … names duplicated, 0 writes refused”. Highlight the number.

**Say** (slow, a pause after “users”):
> Hundreds of duplicate users. Not one error. That's what one old line can cost you when you move from Neo4j to Relate.

---

## 0:08–0:22 — How it happens

**On screen:** `api/models/users.js`, lines 10–17 ([open on GitHub](https://github.com/neo4j-examples/neo4j-movies-template/blob/a283f60d357c4bce5e6c5057f128fc43a023ad2c/api/models/users.js#L10-L17)); move the cursor from `MATCH` to `CREATE`. Cut to `setup.cql`, line 11 ([open on GitHub](https://github.com/neo4j-examples/neo4j-movies-template/blob/a283f60d357c4bce5e6c5057f128fc43a023ad2c/setup.cql#L11)) and highlight it.

**Say:**
> Here's how. An official Neo4j example: sign-up checks the name is free, then creates the user. One schema line makes that safe. But it's old syntax. Relate rejects it. The sign-up still runs. And nobody tells you.

---

## 0:22–0:42 — The relief: one link, six seconds

**On screen:** The live page, section **2. Check your own project**. Click **Official Neo4j example: neo4j-movies-template** (pinned to the same commit). Result: “23 plan built · 7 rejected · 0 need review”. Scroll to the red card **AT RISK: User.username** and stop on “Replace it with (planned by Relate just now: PLAN_BUILT)”.

**Say:**
> Relate Doctor finds it before your users do. Any public repository. One link. Six seconds. Nothing to install: the real Relate planner runs right inside this browser tab. Seven rejected statements. Three keys left unprotected. And a fix Relate has already accepted.

---

## 0:42–1:02 — The depth: a Relate graph and one patch

**On screen:** The app (`http://127.0.0.1:8620`) → **Check my project (.zip)** → `movies.zip`. Result: 36 / 7 / 20 and “4 guarantees quietly went missing”. Click **User.username** → **See the graph**. Then **Summary** → **Build the migration patch**; hold on “Rejected: 7 → 0 · guarantees lost: 4 → 0”.

**Say:**
> Want the whole picture? The app turns your project into a Relate graph: the rejected rule, the property it guarded, every query still leaning on it. Then one patch, re-checked on a copy. Seven rejections: zero. Four lost guarantees: zero. Your files: untouched.

---

## 1:02–1:20 — The proof

**On screen:** Terminal 3. Type and run the script live, wait about five seconds, hold on the last two lines.

```bash
python scripts/race_proof.py
```

**Say:**
> Is the risk real? A thousand names, eight writers racing for each, on a real Relate server. Without the rule: hundreds of duplicates, and not one write fails. With it: zero.

---

## 1:20–1:33 — It even catches what nobody wrote

**On screen:** The live page. Click **Neo4j Labs: llm-graph-builder**. About eight seconds later, scroll to **UNDECLARED RULES (3)** and hold on **Document.fileName — 4 MERGE queries**.

**Say:**
> It even catches rules nobody wrote. This Neo4j Labs project creates documents by file name, and I found no constraint for that in the repository.

---

## 1:33–1:54 — Trust, then the call to action

**On screen:** The fineprint under the repository box (“on larger projects the two can differ by a few queries”). Then a clean end card: the page address in large text, `nurready-cmyk.github.io/relate-doctor`, and the words “Paste your repository.”

**Say:**
> Your queries are only planned, never run. A plan is not proof of identical results, and we tell you so. Moving to Relate? Paste your repository. Find out before your users do. Relate Doctor.

## Rules while recording

- Say “potential risks”, never “bugs we found in Neo4j's examples”.
- Sell with pace, not with claims: every number on screen must be the number you say. Pause one beat after each number.
- The old syntax was removed in Neo4j 5 as well; do not present it as a Relate-only incompatibility.
- Duplicates without a constraint are normal database behaviour; do not present them as a Relate defect.
- The browser shows three lost uniqueness keys; the full app counts four lost guarantees, because it also checks the rejected mandatory-property rule on `RATED.rating`, which the browser does not check. Both are right; say each number only over its own screen.
- The race numbers differ on every run (390 to more than 600 in our 14 runs). The words say “hundreds”, so any run works; if you also want to say the number, say exactly the one on screen. Restart the server before every take.
- The waits in the browser (about 6 and 8 seconds) may be cut in editing; do not speed up the result itself.
- If any other number on screen differs from the script, stop and re-check; do not talk over it.
