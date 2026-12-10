import init, { RelateDb } from "./wasm/relate.js";
import { planQuery, replanRecorded, buildRiskGraph, checkOwn } from "./live-core.js";

const $ = id => document.getElementById(id);
const el = (tag, text, cls) => { const e = document.createElement(tag); if (text !== undefined) e.textContent = text; if (cls) e.className = cls; return e; };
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
  det.append(el("summary", `Show the Cypher and its ${g.rows.length} rows`), el("pre", g.cypher), table(g.rows));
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
  if (!total) { out.replaceChildren(el("p", "Nothing to check: no Cypher statement was found. This is not a clean result.", "risk-sum state-not_analysed")); return; }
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
        d.append(el("p", "Replace it with (planned by Relate just now: " + r.fixVerdict.status + "):", "fineprint"), el("pre", r.fix, "own-fix"));
      }
      const det = el("details");
      det.append(el("summary", `Show the Cypher and its ${r.rows.length} rows`), el("pre", res.cypher), table(r.rows));
      d.append(det);
      parts.push(d);
    });
  } else {
    const msg = res.counts.REJECTED || res.review.length
      ? "No lost uniqueness found by this check. Rejected statements and reviews are listed below."
      : `No lost uniqueness found, and all ${total} statements build a plan. A plan does not prove the same results as on Neo4j.`;
    parts.push(el("p", msg, "risk-sum"));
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

async function ownFiles() {
  const files = [...($("own-files").files || [])];
  const typed = $("own").value;
  const list = typed.trim() ? [{ name: "pasted", text: typed }] : [], skipped = [];
  for (const f of files) {
    if (!/\.(cypher|cql|txt)$/i.test(f.name)) { skipped.push(`${f.name} was not read: only .cypher, .cql and .txt files are read here.`); continue; }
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
  try {
    await init({ module_or_path: await fetchEngine(status) });
  } catch (e) {
    status.textContent = "The WebAssembly engine could not be loaded in this browser: " + (e && e.message ? e.message : e);
    return;
  }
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
  $("own-files").addEventListener("change", () => { if ($("own-files").files.length) runOwn(rec); });
  OWN_EXAMPLES.forEach(([name, text]) => {
    const b = el("button", name, "secondary live-ex"); b.type = "button";
    b.addEventListener("click", () => { $("own").value = text; $("own-files").value = ""; runOwn(rec); });
    $("own-examples").append(b);
  });
  ["btn-plan", "btn-risk", "btn-all", "btn-own"].forEach(id => { $(id).disabled = id !== "btn-plan" && !rec; });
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
