import init, { RelateDb } from "./wasm/relate.js";
import { planQuery, replanRecorded, buildRiskGraph } from "./live-core.js";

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

function renderAll(res) {
  $("all-summary").textContent = `${res.same} of ${res.total} queries get the same planner verdict as in the recorded run.` + (res.same === res.total ? "" : ` ${res.total - res.same} differ — listed below.`);
  const diffs = res.rows.filter(r => !r.same);
  $("all-diffs").replaceChildren(...diffs.map(r => {
    const d = el("div", undefined, "diff-row");
    d.append(el("code", where(r), "risk-loc"), el("span", `recorded ${r.recorded} → live ${r.live}`), el("p", r.message, "fineprint"));
    return d;
  }));
}

async function main() {
  const status = $("engine-status");
  if (location.protocol === "file:") { $("file-warning").hidden = false; status.textContent = "Engine not loaded (file:// page)."; return; }
  try {
    await init();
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
  ["btn-plan", "btn-risk", "btn-all"].forEach(id => { $(id).disabled = id !== "btn-plan" && !rec; });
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
