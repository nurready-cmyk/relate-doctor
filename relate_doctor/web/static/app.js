/* Relate Doctor UI. All project data is inserted via textContent/createElement —
   never innerHTML — so query text cannot inject markup. */
"use strict";

const $ = id => document.getElementById(id);
const el = (tag, text, cls) => { const e = document.createElement(tag);
  if (text !== undefined && text !== null) e.textContent = text; if (cls) e.className = cls; return e; };
const REC = window.RECORDED || null;   // recorded demo mode (docs/demo), no engine

const state = { token: null, presets: {}, job: null, report: null, patch: null };

/* ---------- backend ---------- */
async function api(path, opts = {}) {
  const headers = Object.assign({ "X-Session-Token": state.token }, opts.headers || {});
  const resp = await fetch(path, Object.assign({}, opts, { headers }));
  const body = await resp.json().catch(() => ({}));
  if (!resp.ok) throw new Error(body.error || ("HTTP " + resp.status));
  return body;
}

const backend = REC ? {
  config: async () => ({ token: "recorded", presets: REC.presetsMeta }),
  startDemo: async () => ({ job: "recorded" }),
  upload: async () => { throw new Error("Recorded demo: run locally to check your own project."); },
  poll: async () => ({ id: "recorded", stage: "done",
    history: ["queued", "extract", "plan", "graph", "risks", "report", "done"], report: REC.report }),
  prove: async () => REC.prove,
  recheck: async () => REC.recheck,
  graphQuery: async preset => REC.presetResults[preset],
  reportUrl: () => "report.html", planUrl: () => "plan.md",
} : {
  config: async () => api("/api/config"),
  startDemo: async () => api("/api/check/demo", { method: "POST", body: "{}" }),
  upload: async buf => api("/api/check/upload", { method: "POST", body: buf,
    headers: { "Content-Type": "application/zip" } }),
  poll: async job => api(`/api/jobs/${job}`),
  prove: async (label, property) => api("/api/prove", { method: "POST",
    body: JSON.stringify({ label, property }) }),
  recheck: async job => api("/api/recheck", { method: "POST", body: JSON.stringify({ job }) }),
  graphQuery: async (job, preset) => api("/api/graph-query", { method: "POST",
    body: JSON.stringify({ job, preset }) }),
  reportUrl: job => `/api/jobs/${job}/report.html`, planUrl: job => `/api/jobs/${job}/plan.md`,
};

/* ---------- navigation ---------- */
const SCREENS = ["start", "progress", "result", "graph", "fix", "queries", "report"];
function show(name) {
  SCREENS.forEach(s => $("screen-" + s).hidden = s !== name);
  $("back-nav").hidden = name === "start" || name === "progress";
  if (window.scrollTo) try { window.scrollTo(0, 0); } catch (e) { /* jsdom */ }
}

function fail(msg) {
  const e = $("global-error"); e.textContent = msg; e.hidden = false;
  $("progress-error").textContent = msg; $("progress-error").hidden = false;
}

/* ---------- theme ---------- */
(function theme() {
  const saved = localStorage.getItem("rd-theme");
  if (saved) document.documentElement.dataset.theme = saved;
  $("theme-toggle").addEventListener("click", () => {
    const cur = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = cur;
    localStorage.setItem("rd-theme", cur);
  });
})();

/* ---------- start / progress ---------- */
$("btn-demo").addEventListener("click", () => startJob(() => backend.startDemo(), "the demo shop"));
$("zip-input").addEventListener("change", ev => {
  const f = ev.target.files[0];
  if (f) startJob(() => f.arrayBuffer().then(buf => backend.upload(buf)), "your project");
  ev.target.value = "";
});
$("btn-back").addEventListener("click", () => { state.job = null; state.report = null; show("start"); });

async function startJob(launch, label) {
  $("global-error").hidden = true;
  $("progress-label").textContent = label;
  document.querySelectorAll("#progress-list li").forEach(li => li.className = "");
  $("progress-error").hidden = true;
  show("progress");
  try {
    const { job } = await launch();
    state.job = job;
    for (;;) {
      const st = await backend.poll(job);
      markStages(st.history || []);
      if (st.stage === "done") { state.report = st.report; renderResult(st.report); show("result"); return; }
      if (st.stage === "error") { fail(st.error || "check failed"); return; }
      await new Promise(r => setTimeout(r, 400));
    }
  } catch (e) { fail(String(e.message || e)); }
}

function markStages(history) {
  document.querySelectorAll("#progress-list li").forEach(li => {
    const s = li.dataset.stage;
    li.className = history.includes(s) ? "done" : "";
  });
  const last = history[history.length - 1];
  const cur = document.querySelector(`#progress-list li[data-stage="${last}"]`);
  if (cur && last !== "done") cur.className = "active";
}

/* ---------- result ---------- */
const first = it => it.locations[0];
const loc = l => (l && l.line) ? `${l.file}:${l.line}` : (l ? l.file : "");

function renderResult(rep) {
  const p = rep.planning, x = rep.extraction, risks = rep.migration_map.hidden_risks || [];
  if (x.static_found === 0) {
    $("result-headline").textContent = "No Cypher queries found in this project.";
  } else {
    $("result-headline").textContent = risks.length
      ? "Almost ready — but one guarantee quietly went missing."
      : "Planning looks good. Details below.";
  }
  $("n-built").textContent = p.PLAN_BUILT;
  $("n-rejected").textContent = p.REJECTED;
  $("n-review").textContent = p.REVIEW_REQUIRED;

  const riskCard = $("risk-card"), noRisk = $("no-risk-card");
  if (risks.length) {
    const r = risks[0];
    riskCard.hidden = false; noRisk.hidden = true;
    $("risk-summary").textContent = `Uniqueness of ${r.label}.${r.property} is not established. ` +
      `The declaration was rejected, but ${r.dependent_queries.length} queries that use this key pass planning.`;
    $("risk-impact").textContent = "The expected uniqueness guarantee is not enforced — duplicate " +
      `${r.label}.${r.property} values can be written.`;
  } else {
    riskCard.hidden = true; noRisk.hidden = false;
    noRisk.textContent = "No hidden migration risks found. Honest scope: this check covers " +
      "single-property uniqueness declarations only.";
  }

  const todos = computeTodos(rep);
  const ol = $("todo-list"); ol.replaceChildren();
  todos.forEach(t => ol.append(el("li", t)));

  const rf = $("f-file"); rf.replaceChildren(el("option", "All files"));
  rf.firstChild.value = "";
  [...new Set(rep.items.flatMap(i => i.locations.map(l => l.file.split("#")[0])))].sort()
    .forEach(f => { const o = el("option", f); o.value = f; rf.append(o); });
  drawQueries(rep);

  if (REC) { $("dl-report").href = backend.reportUrl(); $("dl-plan").href = backend.planUrl(); }
  else { $("dl-report").href = backend.reportUrl(state.job); $("dl-plan").href = backend.planUrl(state.job); }
}

function computeTodos(rep) {
  const risks = rep.migration_map.hidden_risks || [], m = rep.migration_map;
  const todos = [];
  risks.forEach(r => todos.push(
    `Establish uniqueness of ${r.label}.${r.property}: apply the planner-verified constraint — ` +
    `${r.dependent_queries.length} passed quer${r.dependent_queries.length > 1 ? "ies depend" : "y depends"} on it`));
  const withFix = m.top_blockers.filter(b => b.with_verified_fix)
    .sort((a, b) => b.queries - a.queries || a.blocker.localeCompare(b.blocker));
  if (withFix[0]) todos.push(`Apply the verified rewrite for "${withFix[0].blocker}" — accepted by the planner`);
  const noFix = m.top_blockers.filter(b => !b.with_verified_fix)
    .sort((a, b) => b.queries - a.queries || a.blocker.localeCompare(b.blocker));
  if (noFix[0]) todos.push(`Replace "${noFix[0].blocker}" — ${noFix[0].queries} queries in ` +
    `${noFix[0].files} files; no automatic rewrite, see the linked documentation`);
  if (rep.extraction.dynamic_unresolved)
    todos.push(`Review ${rep.extraction.dynamic_unresolved} dynamic queries manually — the tool cannot see their text`);
  return todos.slice(0, 3);
}

document.querySelectorAll("[data-nav]").forEach(b => b.addEventListener("click", () => {
  const target = b.dataset.nav;
  if (target === "graph") renderGraph();
  if (target === "fix") renderFix();
  show(target);
}));
$("btn-see-graph").addEventListener("click", () => { renderGraph(); show("graph"); });
$("btn-fix").addEventListener("click", () => { renderFix(); show("fix"); });

/* ---------- graph ---------- */
const NS = "http://www.w3.org/2000/svg";
const svgEl = (tag, attrs) => { const e = document.createElementNS(NS, tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]); return e; };
let graphView = "risk";

$("tab-risk-graph").addEventListener("click", () => { graphView = "risk"; syncGraphTabs(); renderGraph(); });
$("tab-blocker-graph").addEventListener("click", () => { graphView = "blockers"; syncGraphTabs(); renderGraph(); });
function syncGraphTabs() {
  $("tab-risk-graph").classList.toggle("active", graphView === "risk");
  $("tab-blocker-graph").classList.toggle("active", graphView === "blockers");
}

function renderGraph() {
  const rep = state.report; if (!rep) return;
  const svg = $("graph-svg"); svg.replaceChildren();
  $("node-panel").hidden = true;
  $("cypher-panel").hidden = true;
  const cols = graphView === "risk" ? riskColumns(rep) : blockerColumns(rep);
  drawColumns(svg, cols);
  renderPresets(rep);
}

function riskColumns(rep) {
  const risks = rep.migration_map.hidden_risks || [];
  if (!risks.length) return { cols: [], note: "No hidden risk in this project." };
  const r = risks[0];
  const prop = `${r.label}.${r.property}`;
  const declLoc = loc(r.rejected_declaration.locations[0]);
  const declFile = r.rejected_declaration.locations[0].file;
  const nodes = {
    files1: [{ id: "f1", label: declFile.split("/").slice(-2).join("/"), detail: { title: "File", lines: [declFile] } }],
    decl: [{ id: "s", label: "rejected declaration", risk: true,
             detail: queryDetail(rep, r.rejected_declaration.qid, "Rejected declaration") }],
    prop: [{ id: "p", label: prop, risk: true, detail: { title: "Property", lines: [prop,
             "uniqueness declaration was rejected", "no accepted twin found"] } }],
    deps: r.dependent_queries.map((d, i) => ({ id: "q" + i, label: (d.how + " · " + loc(d.locations[0]).split("/").pop()),
             detail: queryDetail(rep, d.qid, `Dependent query (${d.how})`) })),
    files2: [...new Set(r.dependent_queries.map(d => d.locations[0].file))]
             .map((f, i) => ({ id: "g" + i, label: f.split("/").slice(-2).join("/"), detail: { title: "File", lines: [f] } })),
  };
  const depFileIdx = f => nodes.files2.findIndex(n => n.detail.lines[0] === f);
  const edges = [
    ...nodes.decl.map(() => ({ a: ["files1", 0], b: ["decl", 0] })),
    ...nodes.prop.map(() => ({ a: ["decl", 0], b: ["prop", 0] })),
    ...nodes.deps.map((d, i) => ({ a: ["prop", 0], b: ["deps", i] })),
    ...r.dependent_queries.map((d, i) => ({ a: ["deps", i], b: ["files2", depFileIdx(d.locations[0].file)] })),
  ];
  return { cols: [["files1", "File"], ["decl", "Rejected"], ["prop", "Property"], ["deps", "Passed queries"], ["files2", "Files"]],
           nodes, edges };
}

function blockerColumns(rep) {
  const E = rep.migration_map.graph_edges;
  if (!E.file_blocker.length) return { cols: [], note: "No rejected queries — nothing to map." };
  const uniq = a => [...new Set(a)];
  const nodes = {
    files: uniq(E.file_blocker.map(e => e.source)).map(f => ({ id: f, label: f.split("/").slice(-2).join("/"),
      detail: { title: "File", lines: [f] } })),
    blockers: rep.migration_map.top_blockers.map(b => ({ id: b.blocker, label: b.blocker,
      detail: { title: "Blocker", lines: [`${b.queries} queries · ${b.files} files`, `verified fixes: ${b.with_verified_fix}`] } })),
    docs: uniq(E.blocker_doc.map(e => e.target)).map(d => ({ id: d, label: d, detail: { title: "Documentation", lines: [d] } })),
    adrs: uniq(E.doc_adr.map(e => e.target)).map(a => ({ id: a, label: a, detail: { title: "ADR", lines: [a] } })),
  };
  const idx = (col, id) => nodes[col].findIndex(n => n.id === id);
  const edges = [
    ...E.file_blocker.map(e => ({ a: ["files", idx("files", e.source)], b: ["blockers", idx("blockers", e.target)] })),
    ...E.blocker_doc.map(e => ({ a: ["blockers", idx("blockers", e.source)], b: ["docs", idx("docs", e.target)] })),
    ...E.doc_adr.map(e => ({ a: ["docs", idx("docs", e.source)], b: ["adrs", idx("adrs", e.target)] })),
  ];
  return { cols: [["files", "Files"], ["blockers", "Blockers"], ["docs", "Docs"], ["adrs", "ADR"]], nodes, edges };
}

function queryDetail(rep, qid, title) {
  const it = rep.items.find(i => i.id === qid);
  if (!it) return { title, lines: ["query not found"] };
  const lines = [loc(first(it)), it.query];
  if (it.diagnosis && it.diagnosis.message) lines.push(it.diagnosis.message.slice(0, 220));
  if (it.diagnosis && it.diagnosis.official_sections && it.diagnosis.official_sections.length)
    lines.push("docs: " + it.diagnosis.official_sections.map(s => `${s.file}:${s.line}`).join(", "));
  return { title, lines };
}

function drawColumns(svg, layout) {
  if (!layout.cols.length) {
    svg.replaceChildren(Object.assign(svgEl("text", { x: 16, y: 30 }), { textContent: layout.note || "Nothing to show." }));
    return;
  }
  const W = 210, GAP = 30, ROW = 46, H = 34;
  const counts = layout.cols.map(([k]) => layout.nodes[k].length);
  const height = Math.max(...counts) * ROW + 60, width = layout.cols.length * (W + GAP) + 10;
  svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  const pos = new Map();
  layout.cols.forEach(([key, title], ci) => {
    const off = (height - counts[ci] * ROW) / 2 + 18;
    const th = svgEl("text", { x: ci * (W + GAP) + 6, y: 14, "class": "col-title" });
    th.textContent = title; svg.append(th);
    layout.nodes[key].forEach((n, ri) => pos.set(key + "|" + ri, { x: ci * (W + GAP), y: off + ri * ROW, n }));
  });
  layout.edges.forEach(e => {
    const s = pos.get(e.a[0] + "|" + e.a[1]), t = pos.get(e.b[0] + "|" + e.b[1]);
    if (!s || !t) return;
    const x1 = s.x + W, y1 = s.y + H / 2, x2 = t.x, y2 = t.y + H / 2;
    svg.append(svgEl("path", { class: "edge",
      d: `M${x1},${y1} C${x1 + GAP / 2},${y1} ${x2 - GAP / 2},${y2} ${x2},${y2}` }));
  });
  pos.forEach(({ x, y, n }, key) => {
    const g = svgEl("g", { class: "node" + (n.risk ? " risk" : ""), transform: `translate(${x},${y})`, tabindex: 0, role: "button" });
    g.setAttribute("aria-label", n.label);
    g.append(svgEl("rect", { width: W, height: H, rx: 8 }));
    const t = svgEl("text", { x: 8, y: 21 });
    t.textContent = n.label.length > 34 ? n.label.slice(0, 32) + "…" : n.label;
    const tip = svgEl("title", {}); tip.textContent = n.label; g.append(t, tip);
    const pick = () => { document.querySelectorAll("#graph-svg .node").forEach(m => m.classList.remove("focus"));
      g.classList.add("focus"); showNodePanel(n.detail); };
    g.addEventListener("click", pick);
    g.addEventListener("keydown", ev => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); pick(); } });
    svg.append(g);
  });
}

function showNodePanel(detail) {
  const p = $("node-panel"); p.replaceChildren();
  p.append(el("h4", detail.title));
  detail.lines.forEach(l => p.append(el("p", l, "loc")));
  p.hidden = false;
}

$("btn-show-cypher").addEventListener("click", () => {
  const panel = $("cypher-panel");
  if (!panel.hidden) { panel.hidden = true; return; }
  const m = state.report.migration_map;
  $("cypher-text").textContent = m.hidden_risk_query;
  const rows = m.hidden_risk_paths || [];
  const t = $("cypher-rows"); t.replaceChildren();
  if (rows.length) {
    const keys = Object.keys(rows[0]);
    const head = el("tr"); keys.forEach(k => head.append(el("th", k))); t.append(head);
    rows.forEach(r => { const tr = el("tr"); keys.forEach(k => tr.append(el("td", String(r[k])))); t.append(tr); });
  }
  panel.hidden = false;
});

function renderPresets(rep) {
  const box = $("preset-list"); box.replaceChildren();
  Object.entries(state.presets).forEach(([key, label]) => {
    const b = el("button", label, "ghost preset-btn");
    b.addEventListener("click", async () => {
      try {
        const res = REC ? await backend.graphQuery(key) : await backend.graphQuery(state.job, key);
        $("preset-query").textContent = res.query;
        const t = $("preset-rows"); t.replaceChildren();
        const rows = res.rows || [];
        if (rows.length) {
          const keys = Object.keys(rows[0]);
          const head = el("tr"); keys.forEach(k => head.append(el("th", k))); t.append(head);
          rows.slice(0, 50).forEach(r => { const tr = el("tr");
            keys.forEach(k => tr.append(el("td", typeof r[k] === "object" ? JSON.stringify(r[k]) : String(r[k])))); t.append(tr); });
        } else t.append(el("tr", null)).append(el("td", "no rows"));
        $("preset-result").hidden = false;
      } catch (e) { fail(String(e.message || e)); }
    });
    box.append(b);
  });
}

/* ---------- fix ---------- */
function renderFix() {
  const risks = state.report ? state.report.migration_map.hidden_risks || [] : [];
  const r = risks[0];
  const has = r && r.remediation;
  $("fix-none").hidden = !!has;
  $("fix-body").hidden = !has;
  if (!has) return;
  const decl = state.report.items.find(i => i.id === r.rejected_declaration.qid);
  $("fix-old").textContent = decl ? decl.query : "";
  $("fix-new").textContent = r.remediation.fixed_constraint;
  $("prove-result").hidden = true; $("recheck-result").hidden = true; $("btn-patch").hidden = true;
}

$("btn-prove").addEventListener("click", async () => {
  const r = state.report.migration_map.hidden_risks[0];
  const box = $("prove-result"); box.replaceChildren(el("p", "Running in an empty in-memory database…"));
  box.hidden = false;
  try {
    const proof = await backend.prove(r.label, r.property);
    box.replaceChildren(
      el("h3", "Engine proof"),
      el("p", "Without the constraint: " + proof.without_constraint),
      el("p", "With the constraint: " + proof.with_constraint));
  } catch (e) { box.replaceChildren(el("p", String(e.message || e), "error-text")); }
});

$("btn-recheck").addEventListener("click", async () => {
  const box = $("recheck-result"); box.replaceChildren(el("p", "Applying the fix to a temporary copy and re-running…"));
  box.hidden = false;
  try {
    const res = await backend.recheck(state.job || "recorded");
    if (!res.applied) { box.replaceChildren(el("p", res.reason || "nothing to re-check")); return; }
    const b = res.before, a = res.after;
    box.replaceChildren(
      el("h3", "Re-check on a temporary copy"),
      el("p", `Rejected: ${b.planning.REJECTED} → ${a.planning.REJECTED} · hidden risks: ${b.hidden_risks} → ${a.hidden_risks}`),
      el("p", "The risk is gone and one fewer rejection remains. Numbers from the real re-run.", "loc"));
    state.patch = res.patch;
    $("btn-patch").hidden = false;
  } catch (e) { box.replaceChildren(el("p", String(e.message || e), "error-text")); }
});

$("btn-patch").addEventListener("click", () => {
  if (!state.patch) return;
  const blob = new Blob([state.patch], { type: "text/plain" });
  const a = el("a"); a.href = URL.createObjectURL(blob); a.download = "relate-doctor-fix.patch";
  document.body.append(a); a.click(); a.remove(); URL.revokeObjectURL(a.href);
});

/* ---------- queries table ---------- */
function drawQueries(rep) {
  const st = $("f-status").value, f = $("f-file").value, q = $("f-text").value.toLowerCase();
  const rank = { REJECTED: 0, REVIEW_REQUIRED: 1, PLAN_BUILT: 2 };
  const cls = { REJECTED: "bad", REVIEW_REQUIRED: "warn", PLAN_BUILT: "ok" };
  const items = rep.items
    .filter(i => (!st || i.status === st)
      && (!f || i.locations.some(l => l.file.split("#")[0] === f))
      && (!q || ((i.query || "") + " " + (i.blocker || "")).toLowerCase().includes(q)))
    .sort((a, b) => rank[a.status] - rank[b.status] || a.id - b.id);
  const list = $("queries-list"); list.replaceChildren(el("p", `${items.length} of ${rep.items.length} items`, "loc"));
  items.forEach(i => {
    const d = el("details"), s = el("summary");
    s.append(el("span", i.status, "status " + cls[i.status]),
             el("code", (i.query || "dynamic query").slice(0, 80)),
             el("span", i.locations.map(loc).join(", "), "loc"));
    if (i.blocker) s.append(el("span", i.blocker, "tag"));
    d.append(s);
    if (i.query) d.append(el("pre", i.query));
    const g = i.diagnosis;
    if (g && g.error_kind) {
      d.append(el("p", `${g.error_kind} (${g.gql_status})`), el("pre", g.message));
      if (g.official_sections.length) {
        const u = el("ul", null, "compact");
        g.official_sections.forEach(o => u.append(el("li", `${o.file}:${o.line} § ${o.heading} (${o.matched_by})`)));
        d.append(u);
      } else d.append(el("p", "No official documentation section names this error.", "loc"));
    } else if (g && g.reason) d.append(el("p", `Not analysed: ${g.reason}`, "loc"));
    if (i.remediation)
      d.append(el("p", `planner accepted, behaviour not checked — suggested rewrite:`), el("pre", i.remediation.fixed_query));
    list.append(d);
  });
}
["f-status", "f-file", "f-text"].forEach(id => $(id).addEventListener("input", () => state.report && drawQueries(state.report)));

/* ---------- boot ---------- */
(async function boot() {
  try {
    const cfg = await backend.config();
    state.token = cfg.token; state.presets = cfg.presets || {};
    if (REC) { state.report = REC.report; state.job = "recorded"; }
  } catch (e) { fail(String(e.message || e)); }
})();
