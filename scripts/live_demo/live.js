import init, { RelateDb } from "./wasm/relate.js";
import { planQuery, replanRecorded, liveRisk } from "./live-core.js";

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

function renderRisk(res) {
  const out = $("risk-out");
  if (!res) { out.replaceChildren(el("p", "No hidden risk in the recorded run.")); return; }
  const rows = [];
  const line = (label, item, live, cls) => {
    const d = el("div", undefined, "risk-line " + cls);
    d.append(badge(live.status), el("span", label, "risk-label"), el("code", where(item), "risk-loc"));
    return d;
  };
  rows.push(line("declaration of uniqueness for " + res.key, res.declaration.item, res.declaration.live, "decl"));
  res.dependents.forEach(d => rows.push(line("query using the same key", d.item, d.live, "dep")));
  const rejected = res.declaration.live.status === "REJECTED", passed = res.dependents.filter(d => d.live.status === "PLAN_BUILT").length;
  const sum = el("p", rejected && passed
    ? `Live result: the declaration is REJECTED, yet ${passed} of ${res.dependents.length} queries that use ${res.key} still build a plan. Nothing in the migrated project would enforce the uniqueness.`
    : `Live result differs from the recorded finding: declaration ${res.declaration.live.status}, ${passed} of ${res.dependents.length} dependent queries planned. Check the recorded report.`, "risk-sum");
  out.replaceChildren(...rows, sum);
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
  $("btn-risk").addEventListener("click", () => renderRisk(liveRisk(RelateDb, rec)));
  $("btn-all").addEventListener("click", () => renderAll(replanRecorded(RelateDb, rec)));
  ["btn-plan", "btn-risk", "btn-all"].forEach(id => { $(id).disabled = id !== "btn-plan" && !rec; });
  $("btn-plan").disabled = false;
}
main();
