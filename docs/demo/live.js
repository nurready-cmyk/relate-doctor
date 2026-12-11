import init, { RelateDb } from "./wasm/relate.js";
import { planQuery, replanRecorded, buildRiskGraph, checkOwn, kindOf } from "./live-core.js";

const $ = id => document.getElementById(id);
const el = (tag, text, cls) => { const e = document.createElement(tag); if (text !== undefined) e.textContent = text; if (cls) e.className = cls; return e; };
// A Cypher block with a Copy button (only where the browser allows the clipboard).
function codeBlock(text, cls) {
  const pre = el("pre", text, cls);
  if (!(navigator.clipboard && window.isSecureContext)) return pre;
  const box = el("div", undefined, "copyable"), btn = el("button", "Copy", "secondary copy-btn");
  btn.type = "button"; btn.setAttribute("aria-label", "Copy this Cypher");
  btn.addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(text); btn.textContent = "Copied ✓"; }
    catch { btn.textContent = "Select and copy"; }
    setTimeout(() => { btn.textContent = "Copy"; }, 1600);
  });
  box.append(pre, btn);
  return box;
}
const EXAMPLES = [
  ["Old 4.x constraint", "CREATE CONSTRAINT ON (o:Order) ASSERT o.id IS UNIQUE"],
  ["Modern constraint", "CREATE CONSTRAINT order_id IF NOT EXISTS FOR (o:Order) REQUIRE o.id IS UNIQUE"],
  ["exists(n.prop)", "MATCH (n:User) WHERE exists(n.email) RETURN n"],
  ["size(pattern)", "MATCH (n:User) WHERE size((n)-->()) > 1 RETURN n"],
  ["GDS procedure", "CALL gds.pageRank.stream('g') YIELD nodeId RETURN nodeId"],
  ["Plain query", "MATCH (o:Order {id: $id}) RETURN o"],
];

function badge(status) {
  const b = el("span", status, "verdict-status status-" + status.toLowerCase());
  return b;
}

function showVerdict(r) {
  const box = $("verdict"); box.hidden = false;
  box.className = "verdict v-" + r.status.toLowerCase();
  $("verdict-status").textContent = r.status === "PLAN_BUILT" ? "PLAN_BUILT — planner accepted" : r.status === "REJECTED" ? "REJECTED — planner refused" : "REVIEW_REQUIRED";
  $("verdict-message").textContent = r.message;
  const ul = $("verdict-warnings"); ul.replaceChildren(...r.warnings.map(w => el("li", w)));
}

function where(it) { return it.locations.map(l => l.line ? `${l.file}:${l.line}` : l.file).join(", "); }

const DECLARATIONS = [
  ["As in the project (4.x syntax)", null],
  ["Fixed (modern syntax)", "CREATE CONSTRAINT order_id IF NOT EXISTS FOR (o:Order) REQUIRE o.id IS UNIQUE"],
  ["Product.sku in 4.x (declared elsewhere too)", "CREATE CONSTRAINT ON (p:Product) ASSERT p.sku IS UNIQUE"],
];

function headline(g) {
  const key = g.parsed ? `${g.parsed.label}.${g.parsed.property}` : "";
  const n = new Set(g.rows.map(r => r.qid)).size;
  if (g.state === "AT_RISK") return `AT RISK: the declaration is rejected, yet ${n} ${n === 1 ? "query that uses" : "queries that use"} ${key} still ${n === 1 ? "builds" : "build"} a plan.`;
  if (g.state === "DECLARED") return `The planner accepts this declaration of ${key}: the graph returns no hidden risk for it.`;
  if (g.state === "NO_USAGE") return `Rejected, but no accepted demo query uses ${key} as a key: a plain rejection, not a hidden risk.`;
  if (g.state === "COVERED_ELSEWHERE") return `Rejected, but the graph returns no risk row for ${key}: another accepted declaration covers it, or no passed query depends on it.`;
  return "Not analysed: this is not a single-property uniqueness declaration this tool can read. This is not a clean result.";
}

function box(title, sub, cls) {
  const d = el("div", undefined, "gnode " + (cls || ""));
  d.append(el("b", title), el("span", sub));
  return d;
}

function picture(g) {
  const wrap = el("div", undefined, "gpath");
  const first = g.rows[0];
  const deps = el("div", undefined, "gcol");
  const seen = new Set();
  g.rows.forEach(r => {
    const id = `${r.qid}:${r.how}`;
    if (seen.has(id)) return;
    seen.add(id);
    deps.append(box(r.how, `${r.file.split("/").pop()}:${r.line}`));
  });
  wrap.append(box("Declaration", first.decl_file.split("/").pop() + " · REJECTED", "bad"), el("span", "DECLARES · ON →", "gedge"),
              box(`${first.label}.${first.property}`, "property", "bad"), el("span", "← USES_KEY", "gedge"), deps);
  return wrap;
}

function table(rows) {
  const t = el("table", undefined, "grows");
  const head = el("tr");
  ["decl_file", "label", "property", "file", "line", "how"].forEach(c => head.append(el("th", c)));
  t.append(head);
  rows.forEach(r => {
    const tr = el("tr");
    [r.decl_file.split("/").pop(), r.label, r.property, r.file.split("/").pop(), String(r.line), r.how].forEach(v => tr.append(el("td", v)));
    t.append(tr);
  });
  return t;
}

function renderRisk(g) {
  const out = $("risk-out");
  const verdict = el("p", undefined, "gverdict");
  verdict.append(badge(g.declaration.status), el("span", " declaration, judged by the planner just now"));
  const parts = [verdict];
  if (g.declaration.status === "REJECTED") parts.push(el("p", g.declaration.message, "fineprint"));
  parts.push(el("p", headline(g), "risk-sum state-" + g.state.toLowerCase()));
  if (g.rows.length) parts.push(picture(g));
  const det = el("details");
  det.append(el("summary", `Show the Cypher and its ${g.rows.length} rows`), codeBlock(g.cypher), table(g.rows));
  parts.push(det);
  out.replaceChildren(...parts);
}

function askGraph(rec) {
  try { renderRisk(buildRiskGraph(RelateDb, rec, $("decl").value)); }
  catch (e) { $("risk-out").replaceChildren(el("p", "The graph could not be built: " + (e && e.message ? e.message : e) + " This is not a clean result.", "risk-sum")); }
}

const OWN_EXAMPLES = [
  ["Old schema, sign-up queries", `// schema.cql
CREATE CONSTRAINT ON (u:User) ASSERT u.username IS UNIQUE;
CREATE CONSTRAINT movie_id FOR (m:Movie) REQUIRE m.id IS UNIQUE;

// queries the application runs
MATCH (u:User {username: $username}) RETURN u;
CREATE (u:User {id: $id, username: $username, password: $hash}) RETURN u;
MATCH (m:Movie {id: $id}) RETURN m;
MATCH (u:User) WHERE exists(u.email) RETURN u;`],
  ["Modern schema", `CREATE CONSTRAINT user_username IF NOT EXISTS FOR (u:User) REQUIRE u.username IS UNIQUE;
MATCH (u:User {username: $username}) RETURN u;
CREATE (u:User {id: $id, username: $username}) RETURN u;`],
];

const short = (t, n = 160) => { const s = String(t).replace(/\s+/g, " ").trim(); return s.length > n ? s.slice(0, n - 1) + "…" : s; };
const at = l => `${l.file}:${l.line}`;

function renderOwn(res) {
  const out = $("own-out"), parts = [];
  const total = res.items.length;
  if (!total) {
    const why = res.source ? ` in ${res.source}` : "";
    out.replaceChildren(el("p", `Nothing to check: no Cypher query was found${why}${res.dynamic ? ` (${res.dynamic} built at run time)` : ""}. This is not a clean result.`, "risk-sum state-not_analysed"),
                        ...res.notes.map(n => el("p", n, "fineprint")));
    return;
  }
  if (res.source || res.read.code) {
    const src = res.source ? `Read from ${res.source}: ` : "Read: ";
    parts.push(el("p", `${src}${res.read.cypher} Cypher/JSON file(s), ${res.read.code} code file(s), ${res.read.withQueries} with queries. ${total} unique ${total === 1 ? "query" : "queries"} planned${res.dynamic ? `; ${res.dynamic} built at run time, listed for review` : ""}.`, "own-source"));
  }
  const counts = el("div", undefined, "own-counts");
  [["PLAN_BUILT", "plan built"], ["REJECTED", "rejected"], ["REVIEW_REQUIRED", "need review"]].forEach(([k, label]) => {
    const s = el("span"); s.append(badge(String(res.counts[k])), el("span", " " + label)); counts.append(s);
  });
  parts.push(counts);
  if (res.risks.length) {
    res.risks.forEach(r => {
      const qids = [...new Set(r.rows.map(x => x.qid))];
      const d = el("div", undefined, "own-risk");
      d.append(el("p", `AT RISK: ${r.label}.${r.property}. The uniqueness declaration at ${r.rows[0].decl_file}:${declLine(res, r.rows[0].decl_qid)} is rejected, yet ${qids.length} ${qids.length === 1 ? "query that uses" : "queries that use"} this key still ${qids.length === 1 ? "builds" : "build"} a plan. After the move, nothing stops duplicate values.`, "risk-sum"));
      d.append(picture(r));
      if (r.fix) {
        d.append(el("p", "Replace it with (planned by Relate just now: " + r.fixVerdict.status + "):", "fineprint"), codeBlock(r.fix, "own-fix"));
      }
      const det = el("details");
      det.append(el("summary", `Show the Cypher and its ${r.rows.length} rows`), codeBlock(res.cypher), table(r.rows));
      d.append(det);
      parts.push(d);
    });
  } else {
    const msg = res.counts.REJECTED || res.review.length
      ? "No lost uniqueness found by this check. Rejected statements and reviews are listed below."
      : `No lost uniqueness found, and all ${total} statements build a plan. A plan does not prove the same results as on Neo4j.`;
    parts.push(el("p", msg, "risk-sum"));
  }
  if (res.undeclared && res.undeclared.length) {
    parts.push(el("h3", `Undeclared rules (${res.undeclared.length}) — advice, not a migration blocker`));
    parts.push(el("p", "The code gets-or-creates a node by these keys with MERGE, so it assumes one node per key, but no constraint for the key is declared in what was read. Two simultaneous writers can then create two nodes. The constraint may also live outside the repository.", "fineprint"));
    const ul = el("ul", undefined, "own-list");
    res.undeclared.forEach(u => {
      const li = el("li");
      const where = u.queries.slice(0, 4).map(q => `${q.file}:${q.line}`).join(", ") + (u.queries.length > 4 ? ` +${u.queries.length - 4}` : "");
      li.append(el("b", `${u.label}.${u.properties.join(", ")}`), el("span", ` — ${u.queries.length} MERGE ${u.queries.length === 1 ? "query" : "queries"}: `), el("code", where));
      if (u.fix) li.append(el("p", `Declare it (planned by Relate just now: ${u.fixVerdict.status}):`, "fineprint"), codeBlock(u.fix, "own-fix"));
      ul.append(li);
    });
    parts.push(ul);
  }
  const rejected = res.items.filter(i => i.status === "REJECTED");
  if (rejected.length) {
    parts.push(el("h3", `Rejected by the planner (${rejected.length})`));
    const ul = el("ul", undefined, "own-list");
    rejected.forEach(i => { const li = el("li"); li.append(el("code", at(i.locations[0]) + " "), el("span", short(i.query, 90)), el("p", short(i.message, 220), "fineprint")); ul.append(li); });
    parts.push(ul);
  }
  const review = [...res.items.filter(i => i.status === "REVIEW_REQUIRED").map(i => ({ locations: i.locations, reason: i.message })), ...res.review];
  if (review.length) {
    parts.push(el("h3", `Needs review (${review.length})`));
    const ul = el("ul", undefined, "own-list");
    review.forEach(r => { const li = el("li"); li.append(el("code", at(r.locations[0]) + " "), el("span", short(r.reason, 200))); ul.append(li); });
    parts.push(ul);
  }
  res.notes.forEach(n => parts.push(el("p", n, "risk-sum state-not_analysed")));
  out.replaceChildren(...parts);
}

function declLine(res, qid) { const it = res.items.find(i => i.id === qid); return it ? it.locations[0].line : "?"; }

// ---------- a public GitHub repository, read in this tab ----------
const GH_API = "https://api.github.com", GH_RAW = "https://raw.githubusercontent.com";
const SKIP_DIRS = new Set(["node_modules", ".git", ".venv", "venv", "bower_components"]);
const JS_OUTPUT = new Set(["dist", "build", ".next", "coverage"]);
const UNREAD = /\.(java|kt|kts|scala|groovy|clj|go|cs|rb|php|rs|ex|exs|swift|dart|ipynb|vue|svelte)$/i;
const REPO_LIMITS = { files: 400, fileBytes: 400 * 1024 };
const REPO_EXAMPLES = [
  ["Official Neo4j example: neo4j-movies-template", "https://github.com/neo4j-examples/neo4j-movies-template/tree/a283f60d357c4bce5e6c5057f128fc43a023ad2c"],
  ["Neo4j Labs: llm-graph-builder", "https://github.com/neo4j-labs/llm-graph-builder/tree/a728de68d8c75720081816d47b5900a84d93fdcf"],
];

export function parseRepo(text) {
  const t = String(text).trim().replace(/\.git$/, "").replace(/\/+$/, "");
  const m = /^(?:https?:\/\/)?(?:www\.)?github\.com\/([\w.-]+)\/([\w.-]+)(?:\/(?:tree|commit)\/([\w./-]+))?$/i.exec(t) || /^([\w.-]+)\/([\w.-]+)$/.exec(t);
  return m ? { owner: m[1], repo: m[2], ref: m[3] || null } : null;
}

async function ghJson(url) {
  let r;
  try { r = await fetch(url, { headers: { Accept: "application/vnd.github+json" } }); }
  catch { throw new Error("GitHub could not be reached. Check the internet connection and try again."); }
  if (r.status === 403 || r.status === 429) throw new Error("GitHub's hourly limit for anonymous visitors (60 requests) is reached. Try again in an hour, or run the full tool in a GitHub Codespace or locally: it reads the files on disk and needs no GitHub limit.");
  if (r.status === 404 || r.status === 422) throw new Error("Repository or branch not found, or not public. This page reads public repositories only; for a private one, run the full tool locally or in a Codespace, where your code never leaves your machine.");
  if (!r.ok) throw new Error("GitHub answered " + r.status + ".");
  return r.json();
}

async function repoFiles(spec, say) {
  const base = `${GH_API}/repos/${encodeURIComponent(spec.owner)}/${encodeURIComponent(spec.repo)}`;
  const ref = spec.ref || (await ghJson(base)).default_branch;
  say(`Listing the files of ${spec.owner}/${spec.repo} @ ${ref}…`);
  const tree = await ghJson(`${base}/git/trees/${encodeURIComponent(ref)}?recursive=1`);
  const notes = [];
  if (tree.truncated) notes.push("GitHub returned only part of this very large repository's file list; the rest was not read.");
  const blobs = (tree.tree || []).filter(e => e.type === "blob");
  const unread = blobs.filter(e => UNREAD.test(e.path)).length;
  if (unread) notes.push(`${unread} file(s) in languages this page and the CLI do not read yet (Java, Go, C#, notebooks…) were not checked.`);
  let wanted = blobs.filter(e => {
    const parts = e.path.split("/"), dirs = parts.slice(0, -1), kind = kindOf(e.path);
    if (!kind || dirs.some(d => SKIP_DIRS.has(d))) return false;
    if (/\.txt$/i.test(e.path)) return false;   // as in the CLI: a .txt file in a repository is not a Cypher script
    if (kind === "js" && dirs.some(d => JS_OUTPUT.has(d))) return false;
    return true;
  });
  const big = wanted.filter(e => e.size > REPO_LIMITS.fileBytes);
  if (big.length) notes.push(`${big.length} file(s) larger than 400 KB were not read.`);
  wanted = wanted.filter(e => e.size <= REPO_LIMITS.fileBytes);
  if (wanted.length > REPO_LIMITS.files) { notes.push(`Only the first ${REPO_LIMITS.files} of ${wanted.length} candidate files were read.`); wanted = wanted.slice(0, REPO_LIMITS.files); }
  const files = [];
  let done = 0, next = 0;
  const path = p => p.split("/").map(encodeURIComponent).join("/");
  async function worker() {
    while (next < wanted.length) {
      const e = wanted[next++];
      const r = await fetch(`${GH_RAW}/${encodeURIComponent(spec.owner)}/${encodeURIComponent(spec.repo)}/${path(ref)}/${path(e.path)}`);
      if (r.ok) files.push({ name: e.path, text: await r.text() });
      say(`Downloading files from GitHub: ${++done} of ${wanted.length}…`);
    }
  }
  await Promise.all(Array.from({ length: 8 }, worker));
  files.sort((a, b) => a.name < b.name ? -1 : 1);
  return { files, notes, ref };
}

async function runRepo(rec) {
  const btn = $("btn-repo"), out = $("own-out");
  const spec = parseRepo($("repo").value);
  if (!spec) { out.replaceChildren(el("p", "Give a public repository as https://github.com/owner/name (a /tree/branch-or-commit part is fine).", "risk-sum state-not_analysed")); return; }
  btn.disabled = true; btn.textContent = "Checking…";
  const say = t => out.replaceChildren(el("p", t, "fineprint"));
  try {
    const { files, notes, ref } = await repoFiles(spec, say);
    say(`Planning the queries of ${files.length} files with Relate…`);
    await new Promise(r => setTimeout(r, 30));
    const res = checkOwn(RelateDb, files, rec.report.migration_map.risk_graph_query);
    res.notes.push(...notes);
    res.source = `github.com/${spec.owner}/${spec.repo} @ ${ref.length === 40 ? ref.slice(0, 7) : ref}`;
    renderOwn(res);
  } catch (e) {
    out.replaceChildren(el("p", "The repository could not be checked: " + (e && e.message ? e.message : e) + " This is not a clean result.", "risk-sum state-not_analysed"));
  } finally { btn.disabled = false; btn.textContent = "Check repository"; }
}

async function ownFiles() {
  const files = [...($("own-files").files || [])];
  const typed = $("own").value;
  const list = typed.trim() ? [{ name: "pasted", text: typed }] : [], skipped = [];
  for (const f of files) {
    if (!kindOf(f.name)) { skipped.push(`${f.name} was not read: this page reads .cypher, .cql, .txt, .json, Python, JavaScript and TypeScript files.`); continue; }
    if (f.size > 1024 * 1024) { skipped.push(`${f.name} was not read: larger than 1 MB.`); continue; }
    list.push({ name: f.name, text: await f.text() });
  }
  return { list, skipped };
}

async function runOwn(rec) {
  const btn = $("btn-own"); btn.disabled = true; btn.textContent = "Checking…";
  await new Promise(r => setTimeout(r, 30));   // let the button repaint before the engine works
  try {
    const { list, skipped } = await ownFiles();
    const res = checkOwn(RelateDb, list, rec.report.migration_map.risk_graph_query);
    res.notes.push(...skipped);
    renderOwn(res);
  }
  catch (e) { $("own-out").replaceChildren(el("p", "The check could not finish: " + (e && e.message ? e.message : e) + " This is not a clean result.", "risk-sum state-not_analysed")); }
  finally { btn.disabled = false; btn.textContent = "Check"; }
}

function renderAll(res) {
  $("all-summary").textContent = `${res.same} of ${res.total} queries get the same planner verdict as in the recorded run.` + (res.same === res.total ? "" : ` ${res.total - res.same} differ — listed below.`);
  const diffs = res.rows.filter(r => !r.same);
  $("all-diffs").replaceChildren(...diffs.map(r => {
    const d = el("div", undefined, "diff-row");
    d.append(el("code", where(r), "risk-loc"), el("span", `recorded ${r.recorded} → live ${r.live}`), el("p", r.message, "fineprint"));
    return d;
  }));
}

// Download the engine with visible progress: on a first visit it is the only slow part of the page.
async function fetchEngine(status) {
  const url = new URL("./wasm/relate_bg.wasm", import.meta.url);
  const res = await fetch(url);
  if (!res.ok || !res.body) return url;
  const reader = res.body.getReader(), parts = [];
  let got = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    parts.push(value); got += value.length;
    status.textContent = `Loading the Relate engine into this tab: ${(got / 1048576).toFixed(1)} of 7.0 MB. Only on the first visit; the browser keeps it.`;
  }
  return new Blob(parts, { type: "application/wasm" }).arrayBuffer();
}

async function main() {
  const status = $("engine-status");
  if (location.protocol === "file:") { $("file-warning").hidden = false; status.textContent = "Engine not loaded (file:// page)."; return; }
  status.setAttribute("aria-busy", "true");
  try {
    const engine = await fetchEngine(status);
    status.textContent = "Starting the Relate engine…";
    await init({ module_or_path: engine });
  } catch (e) {
    status.setAttribute("aria-busy", "false"); status.classList.add("failed");
    status.textContent = "The WebAssembly engine could not be loaded in this browser: " + (e && e.message ? e.message : e);
    return;
  }
  status.setAttribute("aria-busy", "false"); status.classList.add("ready");
  status.textContent = "Engine ready: Relate (WebAssembly) 1.5.0 running in this tab.";
  const ex = $("examples");
  EXAMPLES.forEach(([name, q]) => {
    const b = el("button", name, "secondary live-ex"); b.type = "button";
    b.addEventListener("click", () => { $("q").value = q; $("btn-plan").click(); });
    ex.append(b);
  });
  $("q").value = EXAMPLES[0][1];
  const rec = window.RECORDED;
  if (rec) $("rec-version").textContent = rec.report.tool.relate_version;
  $("btn-plan").addEventListener("click", () => showVerdict(planQuery(RelateDb, $("q").value)));
  $("btn-risk").addEventListener("click", () => askGraph(rec));
  $("btn-all").addEventListener("click", () => renderAll(replanRecorded(RelateDb, rec)));
  $("btn-own").addEventListener("click", () => runOwn(rec));
  $("btn-repo").addEventListener("click", () => runRepo(rec));
  $("repo").addEventListener("keydown", e => { if (e.key === "Enter") runRepo(rec); });
  // Cmd/Ctrl+Enter in a text box runs its section.
  [["q", "btn-plan"], ["own", "btn-own"], ["decl", "btn-risk"]].forEach(([box, btn]) =>
    $(box).addEventListener("keydown", e => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); $(btn).click(); } }));
  REPO_EXAMPLES.forEach(([name, url]) => {
    const b = el("button", name, "secondary live-ex"); b.type = "button";
    b.addEventListener("click", () => { $("repo").value = url; runRepo(rec); });
    $("repo-examples").append(b);
  });
  $("own-files").addEventListener("change", () => { if ($("own-files").files.length) runOwn(rec); });
  OWN_EXAMPLES.forEach(([name, text]) => {
    const b = el("button", name, "secondary live-ex"); b.type = "button";
    b.addEventListener("click", () => { $("own").value = text; $("own-files").value = ""; runOwn(rec); });
    $("own-examples").append(b);
  });
  ["btn-plan", "btn-risk", "btn-all", "btn-own", "btn-repo"].forEach(id => { $(id).disabled = id !== "btn-plan" && !rec; });
  $("btn-plan").disabled = false;
  if (!rec) return;
  const qid = rec.report.migration_map.hidden_risks[0].rejected_declaration.qid;
  const original = rec.report.items.find(i => i.id === qid).query;
  DECLARATIONS.forEach(([name, text]) => {
    const b = el("button", name, "secondary live-ex"); b.type = "button";
    b.addEventListener("click", () => { $("decl").value = text || original; askGraph(rec); });
    $("decl-examples").append(b);
  });
  $("decl").value = original;
  askGraph(rec);   // the visitor sees the finding without clicking
}
main();
