/* Relate Doctor UI. All project data is inserted via textContent/createElement —
   never innerHTML — so query text cannot inject markup. */
"use strict";

const $ = id => document.getElementById(id);
const count = (n, one, many) => `${n} ${n === 1 ? one : many}`;
const el = (tag, text, cls) => { const e = document.createElement(tag);
  if (text !== undefined && text !== null) e.textContent = text; if (cls) e.className = cls; return e; };
const REC = window.RECORDED || null;   // recorded demo mode (docs/demo), no engine

const state = { token: null, presets: {}, job: null, report: null, patch: null, riskIndex: 0 };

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
  migrate: async () => REC.migrate,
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
  recheck: async (job, label, property) => api("/api/recheck", { method: "POST",
    body: JSON.stringify({ job, label, property }) }),
  migrate: async job => api("/api/migrate", { method: "POST", body: JSON.stringify({ job }) }),
  graphQuery: async (job, preset) => api("/api/graph-query", { method: "POST",
    body: JSON.stringify({ job, preset }) }),
  reportUrl: job => `/api/jobs/${job}/report.html`, planUrl: job => `/api/jobs/${job}/plan.md`,
};

/* ---------- navigation (persistent, hash-routed) ---------- */
const SCREENS = ["start", "progress", "result", "graph", "fix", "queries", "report"];
const ROUTES = ["result", "graph", "fix", "queries", "report"];

function show(name, push = true) {
  SCREENS.forEach(s => $("screen-" + s).hidden = s !== name);
  const afterCheck = ROUTES.includes(name);
  $("main-nav").hidden = !afterCheck;
  $("back-nav").hidden = !afterCheck;
  document.querySelectorAll("#main-nav .nav-tab").forEach(b =>
    b.classList.toggle("active", b.dataset.route === name));
  if (push && afterCheck && location.hash !== "#/" + name) location.hash = "#/" + name;
  if (window.scrollTo) try { window.scrollTo(0, 0); } catch (e) { /* jsdom */ }
}

window.addEventListener("hashchange", () => {
  const name = location.hash.replace(/^#\//, "");
  if (state.report && ROUTES.includes(name)) {
    if (name === "graph") renderGraph();
    if (name === "fix") renderFix();
    show(name, false);
  }
});

document.querySelectorAll("#main-nav .nav-tab").forEach(b => b.addEventListener("click", () => {
  const name = b.dataset.route;
  if (name === "graph") renderGraph();
  if (name === "fix") renderFix();
  show(name);
}));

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
const zipInput = $("zip-input");   // absent in the recorded demo (no server there)
if (zipInput) zipInput.addEventListener("change", ev => {
  const f = ev.target.files[0];
  if (f) startJob(() => f.arrayBuffer().then(buf => backend.upload(buf)), "your project");
  ev.target.value = "";
});
$("btn-back").addEventListener("click", () => {
  state.job = null; state.report = null; state.riskIndex = 0;
  history.replaceState(null, "", location.pathname);
  show("start", false);
});

async function startJob(launch, label) {
  $("global-error").hidden = true;
  $("progress-label").textContent = label;
  document.querySelectorAll("#progress-list li").forEach(li => li.className = "");
  $("progress-error").hidden = true;
  show("progress", false);
  try {
    const { job } = await launch();
    state.job = job;
    for (;;) {
      const st = await backend.poll(job);
      markStages(st.history || []);
      if (st.stage === "done") {
        state.report = st.report; state.riskIndex = 0;
        renderResult(st.report); show("result"); return;
      }
      if (st.stage === "error") { fail(st.error || "check failed"); return; }
      await new Promise(r => setTimeout(r, 400));
    }
  } catch (e) { fail(String(e.message || e)); }
}

function markStages(history) {
  document.querySelectorAll("#progress-list li").forEach(li => {
    li.className = history.includes(li.dataset.stage) ? "done" : "";
  });
  const last = history[history.length - 1];
  const cur = document.querySelector(`#progress-list li[data-stage="${last}"]`);
  if (cur && last !== "done") cur.className = "active";
}

/* ---------- risk data ---------- */
const first = it => it.locations[0];
const loc = l => (l && l.line) ? `${l.file}:${l.line}` : (l ? l.file : "");
const base = p => p.split("/").pop();
const risks = rep => (rep && rep.migration_map.hidden_risks) || [];
const otherRisks = rep => (rep && rep.migration_map.guarantee_risks) || [];
const GUARANTEE_TITLES = { MANDATORY_PROPERTY: "Mandatory property", NODE_KEY: "Node key", COMPOSITE_UNIQUENESS: "Composite uniqueness" };
const currentRisk = rep => risks(rep)[Math.min(state.riskIndex, risks(rep).length - 1)];

function headline(rep) {
  const p = rep.planning, nRisks = risks(rep).length, x = rep.extraction;
  const partial = rep.coverage && rep.coverage.state === "PARTIAL";
  if (rep.coverage && !partial && rep.coverage.state !== "COMPLETE") return "Nothing was checked — this is not a clean result.";
  if (partial && (x.static_found === 0 || (!p.REJECTED && !risks(rep).length && !otherRisks(rep).length)))
    return "Part of the project was not checked — this is not a clean result.";
  if (x.static_found === 0) return "No static Cypher queries found; dynamic ones need review.";
  const nOther = otherRisks(rep).length, lost = nRisks + nOther;
  if (!p.REJECTED && !p.REVIEW_REQUIRED && !lost) return "All clear at planning level.";
  if (p.REJECTED >= p.PLAN_BUILT && p.REJECTED > 0)
    return `${p.REJECTED} of ${rep.items.length} checks rejected — migration is at the starting line.`;
  if (lost && !p.REJECTED) return "Planning passed — but a hidden risk needs attention.";
  if (lost) return `Almost ready — but ${lost === 1 ? "one guarantee" : lost + " guarantees"} quietly went missing.`;
  return `${count(p.REJECTED, "query", "queries")} rejected — start with the blockers below.`;
}

/* ---------- result ---------- */
function renderResult(rep) {
  const p = rep.planning, rs = risks(rep);
  $("result-headline").textContent = headline(rep);
  $("n-built").textContent = p.PLAN_BUILT;
  $("n-rejected").textContent = p.REJECTED;
  $("n-review").textContent = p.REVIEW_REQUIRED;

  const riskCard = $("risk-card"), noRisk = $("no-risk-card");
  if (rs.length) {
    riskCard.hidden = false; noRisk.hidden = true;
    renderRiskPicker($("risk-picker"), rs, () => { renderRiskCard(rep); });
    renderRiskCard(rep);
  } else {
    riskCard.hidden = true; noRisk.hidden = otherRisks(rep).length > 0;
    noRisk.textContent = "No hidden migration risks found. Honest scope: this check covers " +
      "uniqueness, node key and mandatory-property declarations that queries visibly rely on.";
  }
  const others = otherRisks(rep);
  $("other-risks").hidden = !others.length;
  $("other-risk-list").replaceChildren(...others.map(r => {
    const li = el("li");
    li.append(el("b", `${GUARANTEE_TITLES[r.kind]} ${r.label}.${r.properties.join(", ")}`),
      el("span", ` — declaration rejected (${r.rejected_declaration.file}), yet ` +
        `${count(new Set(r.dependent_queries.map(d => d.qid)).size, "passed query relies", "passed queries rely")} on it.`));
    if (r.remediation) li.append(el("code", r.remediation.fixed_constraint, "other-fix"));
    return li;
  }));

  const undeclared = rep.migration_map.unprotected_keys || [];
  $("undeclared").hidden = !undeclared.length;
  $("undeclared-list").replaceChildren(...undeclared.map(r => {
    const li = el("li"), where = r.queries[0];
    li.append(el("b", `${r.label}.${r.properties.join(", ")}`),
      el("span", ` — ${count(r.queries.length, "query", "queries")}, e.g. ${where.file}${where.line ? ":" + where.line : ""}`));
    if (r.suggestion) li.append(el("code", r.suggestion.constraint, "other-fix"));
    return li;
  }));

  const fixable = rep.items.some(i => i.status === "REJECTED" && i.remediation && i.remediation.verification === "PLAN_BUILT")
    || [...rs, ...others].some(r => r.remediation && r.remediation.verification === "PLAN_BUILT");
  $("migrate-card").hidden = !fixable;
  $("migrate-result").hidden = true; $("migrate-result").replaceChildren();

  const ol = $("todo-list"); ol.replaceChildren();
  computeTodos(rep).forEach(t => ol.append(el("li", t)));

  const rf = $("f-file"); rf.replaceChildren(el("option", "All files"));
  rf.firstChild.value = "";
  [...new Set(rep.items.flatMap(i => i.locations.map(l => l.file.split("#")[0])))].sort()
    .forEach(f => { const o = el("option", f); o.value = f; rf.append(o); });
  drawQueries(rep);

  if (REC) { $("dl-report").href = backend.reportUrl(); $("dl-plan").href = backend.planUrl(); }
  else { $("dl-report").href = backend.reportUrl(state.job); $("dl-plan").href = backend.planUrl(state.job); }
}

function renderRiskCard(rep) {
  const r = currentRisk(rep);
  $("risk-summary").textContent = `Uniqueness of ${r.label}.${r.property} is not established. ` +
    `The declaration was rejected, but ${count(r.dependent_queries.length, "query that uses this key passes", "queries that use this key pass")} planning.`;
  $("risk-impact").textContent = "The expected uniqueness guarantee is not enforced — duplicate " +
    `${r.label}.${r.property} values can be written.`;
}

function renderRiskPicker(container, rs, onChange) {
  container.replaceChildren();
  if (rs.length < 2) { container.hidden = true; return; }
  container.hidden = false;
  container.append(el("span", "Risks found: ", "loc"));
  rs.forEach((r, i) => {
    const b = el("button", `${r.label}.${r.property}`, "ghost picker-btn" + (i === state.riskIndex ? " active" : ""));
    b.addEventListener("click", () => { state.riskIndex = i;
      document.querySelectorAll(".picker-btn").forEach(x => x.classList.remove("active"));
      b.classList.add("active");
      onChange(); });
    container.append(b);
  });
}

function computeTodos(rep) {
  const rs = risks(rep), m = rep.migration_map, todos = [];
  rs.forEach(r => todos.push(
    `Establish uniqueness of ${r.label}.${r.property}: apply the planner-verified constraint — ` +
    `${r.dependent_queries.length} passed quer${r.dependent_queries.length > 1 ? "ies depend" : "y depends"} on it`));
  const withFix = m.top_blockers.filter(b => b.with_verified_fix)
    .sort((a, b) => b.queries - a.queries || a.blocker.localeCompare(b.blocker));
  if (withFix[0]) todos.push(`Apply the verified rewrite for "${withFix[0].blocker}" — accepted by the planner`);
  const noFix = m.top_blockers.filter(b => !b.with_verified_fix)
    .sort((a, b) => b.queries - a.queries || a.blocker.localeCompare(b.blocker));
  if (noFix[0]) todos.push(`Replace "${noFix[0].blocker}" — ${count(noFix[0].queries, "query", "queries")} in ` +
    `${count(noFix[0].files, "file", "files")}; no automatic rewrite, see the linked documentation`);
  const unread = (rep.coverage && rep.coverage.unread_files) || [];
  if (unread.length)
    todos.unshift(`Check by hand ${count(unread.length, "file that was", "files that were")} NOT read: ${unread.slice(0, 5).join(", ")}${unread.length > 5 ? ", …" : ""}`);
  const dynamic = rep.items.filter(i => i.warnings.includes("DYNAMIC_QUERY")).length;
  if (dynamic)
    todos.push(`Review ${count(dynamic, "dynamic query manually — the tool cannot see its text", "dynamic queries manually — the tool cannot see their text")}`);
  return todos.slice(0, 3);
}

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
  $("cypher-panel").hidden = true;
  if (graphView === "risk") renderRiskPicker($("graph-risk-picker"), risks(rep), () => renderGraph());
  else $("graph-risk-picker").replaceChildren(), $("graph-risk-picker").hidden = true;
  const layout = graphView === "risk" ? riskLayout(rep) : blockerLayout(rep);
  drawLayout(svg, layout, rep);
  renderPresets();
}

/* The risk graph is built ONLY from migration_map.risk_graph — rows returned by the
   Relate store (RISK_GRAPH_QUERY). Nothing is assembled from other structures. */
function riskLayout(rep) {
  const r = currentRisk(rep);
  const rows = (rep.migration_map.risk_graph || [])
    .filter(x => r && x.label === r.label && x.property === r.property);
  if (!r || !rows.length) return { levels: [], note: "No hidden risk in this project." };
  const d0 = rows[0];
  const declNode = { id: "s", label: d0.decl_text.length > 42 ? d0.decl_text.slice(0, 40) + "…" : d0.decl_text,
    risk: true, detail: queryDetail(rep, r.rejected_declaration.qid, "Rejected declaration") };
  const propNode = { id: "p", label: `${d0.label}.${d0.property}`, risk: true,
    detail: { title: "Property", lines: [`${d0.label}.${d0.property}`,
      "uniqueness declaration was rejected", "no accepted twin found"] } };
  const depNodes = rows.map((x, i) => ({ id: "q" + i,
    label: `${x.how} · ${base(x.file)}${x.line ? ":" + x.line : ""}`,
    detail: queryDetail(rep, x.qid, `Dependent query (${x.how})`) }));
  const files1 = [{ id: "f1", label: base(d0.decl_file), detail: { title: "File", lines: [d0.decl_file] } }];
  const depFiles = [...new Set(rows.map(x => x.file))];
  const files2 = depFiles.map((f, i) => ({ id: "g" + i, label: base(f), detail: { title: "File", lines: [f] } }));
  const edges = [
    { a: [0, 0], b: [1, 0], label: "CONTAINS" },
    { a: [1, 0], b: [2, 0], label: "DECLARES · ON" },
    ...rows.map((x, i) => ({ a: [2, 0], b: [3, i], label: "USES_KEY" })),
    ...rows.map((x, i) => ({ a: [3, i], b: [4, depFiles.indexOf(x.file)], label: "CONTAINS" })),
  ];
  return { levels: [files1, [declNode], [propNode], depNodes, files2],
           titles: ["File", "Rejected", "Property", "Passed queries", "Files"], edges, rows };
}

function blockerLayout(rep) {
  const E = rep.migration_map.graph_edges;
  if (!E.file_blocker.length) return { levels: [], note: "No rejected queries — nothing to map." };
  const uniq = a => [...new Set(a)];
  const files = uniq(E.file_blocker.map(e => e.source)).map(f => ({ id: f, label: base(f),
    detail: { title: "File", lines: [f] } }));
  const blockers = rep.migration_map.top_blockers.map(b => ({ id: b.blocker, label: b.blocker, wide: true,
    detail: { title: "Blocker", lines: [`${count(b.queries, "query", "queries")} · ${count(b.files, "file", "files")}`, `verified fixes: ${b.with_verified_fix}`] } }));
  const docs = uniq(E.blocker_doc.map(e => e.target)).map(d => ({ id: d, label: d, wide: true,
    detail: { title: "Documentation", lines: [d] } }));
  const adrs = uniq(E.doc_adr.map(e => e.target)).map(a => ({ id: a, label: a, wide: true,
    detail: { title: "ADR", lines: [a] } }));
  const levels = [files, blockers, docs, adrs];
  const idx = (li, id) => levels[li].findIndex(n => n.id === id);
  const edges = [
    ...E.file_blocker.map(e => ({ a: [0, idx(0, e.source)], b: [1, idx(1, e.target)], label: "" })),
    ...E.blocker_doc.map(e => ({ a: [1, idx(1, e.source)], b: [2, idx(2, e.target)], label: "" })),
    ...E.doc_adr.map(e => ({ a: [2, idx(2, e.source)], b: [3, idx(3, e.target)], label: "" })),
  ];
  return { levels, titles: ["Files", "Blockers", "Docs", "ADR"], edges, rows: null };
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

function defaultPanel(rep) {
  const r = currentRisk(rep);
  if (graphView === "risk" && r) {
    return { title: `Hidden risk: ${r.label}.${r.property}`, lines: [
      "The uniqueness declaration was rejected by the Relate planner,",
      `but ${count(r.dependent_queries.length, "query using this key passes", "queries using this key pass")} planning.`,
      "Duplicate values can be written once migrated.",
      "", "Click any node for its query, file, line and engine error."] };
  }
  return { title: "How to read this", lines: ["Click a node to trace its full path.",
    "Every node and edge is a row returned by the Relate store."] };
}

function wrapLabel(text, maxChars) {
  if (text.length <= maxChars) return [text];
  const parts = text.split(" · ");   // keep "file.py:line" together
  if (parts.length === 2 && parts[1].length <= maxChars) return parts;
  let cut = text.lastIndexOf(" ", maxChars);
  if (cut <= 0) cut = maxChars;   // never split inside a word if a space exists
  let rest = text.slice(cut).trim();
  if (rest.length > maxChars) rest = rest.slice(0, maxChars - 1) + "…";
  return [text.slice(0, cut), rest];
}

/* Pure layout: everything on screen is computed here from the layout data and the
   available width only. Mode is decided by the WINDOW width (matchMedia outside),
   never by container quirks. Returns positions; the renderer below only draws. */
function computeGraphLayout(layout, availWidth, narrow) {
  const FS = 13, H = 40, TITLE_H = 24;
  const levels = layout.levels, nLevels = levels.length;
  const nodes = [], titles = [], edges = [];
  const seenLabels = {};
  const dedupeLabel = e => {
    if (!e.label) return "";
    const k = e.label + "|" + e.a[0] + ">" + e.b[0];   // four USES_KEY become one label
    if (seenLabels[k]) return "";
    seenLabels[k] = true;
    return e.label;
  };
  if (!narrow) {
    const longest = Math.max(4, ...layout.edges.map(e => (e.label || "").length));
    const GAP = Math.min(90, Math.max(40, Math.ceil(longest * 6.4 + 14)));
    const W = Math.max(130, Math.min(235, Math.floor((availWidth - 16 - (nLevels - 1) * GAP) / nLevels)));
    const maxRows = Math.max(...levels.map(l => l.length));
    const ROW = Math.max(44, Math.min(56, Math.floor((450 - 70) / Math.max(1, maxRows))));
    const width = nLevels * W + (nLevels - 1) * GAP + 16;
    const height = maxRows * ROW + 70;
    levels.forEach((ns, li) => {
      const off = (height - ns.length * ROW) / 2 + 28;
      titles.push({ text: layout.titles[li], x: li * (W + GAP) + 8, y: 18 });
      ns.forEach((n, ri) => nodes.push({ key: li + "|" + ri, x: li * (W + GAP) + 8, y: off + ri * ROW, n,
        lines: wrapLabel(n.label, Math.max(10, Math.floor((W - 14) / 7))) }));
    });
    layout.edges.forEach(e => {
      const s = nodes.find(n => n.key === e.a[0] + "|" + e.a[1]);
      const t = nodes.find(n => n.key === e.b[0] + "|" + e.b[1]);
      if (!s || !t) return;
      edges.push({ a: e.a, b: e.b, x1: s.x + W, y1: s.y + H / 2, x2: t.x, y2: t.y + H / 2, label: dedupeLabel(e) });
    });
    return { mode: "horizontal", width, height, W, H, GAP, FS, nodes, titles, edges };
  }
  const W = Math.min(Math.max(availWidth - 20, 260), 560);
  const ROW = H + 12, LEVEL_GAP = 58;
  let y = 8;
  levels.forEach((ns, li) => {
    titles.push({ text: layout.titles[li], x: 8, y: y + 14 });
    y += TITLE_H;
    ns.forEach((n, ri) => { nodes.push({ key: li + "|" + ri, x: 8, y, n,
      lines: wrapLabel(n.label, Math.max(10, Math.floor((W - 14) / 7))) }); y += ROW; });
    y += LEVEL_GAP;
  });
  layout.edges.forEach(e => {
    const s = nodes.find(n => n.key === e.a[0] + "|" + e.a[1]);
    const t = nodes.find(n => n.key === e.b[0] + "|" + e.b[1]);
    if (!s || !t) return;
    edges.push({ a: e.a, b: e.b, x1: s.x + W / 2, y1: s.y + H, x2: t.x + W / 2, y2: t.y, label: dedupeLabel(e) });
  });
  return { mode: "vertical", width: W + 16, height: y + 10, W, H, GAP: 0, FS, nodes, titles, edges };
}

function drawLayout(svg, layout, rep) {
  if (!layout.levels.length) {
    const t = svgEl("text", { x: 16, y: 30 }); t.textContent = layout.note || "Nothing to show.";
    svg.append(t); showNodePanel(defaultPanel(rep)); return;
  }
  const narrow = !!(window.matchMedia && window.matchMedia("(max-width: 799px)").matches);
  const avail = svg.parentElement.clientWidth || 1040;   // headless DOMs report 0: use desktop budget
  const L = computeGraphLayout(layout, avail, narrow);
  svg.setAttribute("viewBox", `0 0 ${L.width} ${L.height}`);
  svg.style.minWidth = "0";
  L.titles.forEach(t => {
    const th = svgEl("text", { x: t.x, y: t.y, class: "col-title", "font-size": L.FS });
    th.textContent = t.text; svg.append(th);
  });
  const edgeEls = L.edges.map(e => {
    const path = svgEl("path", { class: "edge",
      d: L.mode === "horizontal"
        ? `M${e.x1},${e.y1} C${e.x1 + L.GAP / 2},${e.y1} ${e.x2 - L.GAP / 2},${e.y2} ${e.x2},${e.y2}`
        : `M${e.x1},${e.y1} C${e.x1},${e.y1 + 24} ${e.x2},${e.y2 - 24} ${e.x2},${e.y2}` });
    svg.append(path);
    if (e.label) {
      const lt = svgEl("text", { class: "edge-label", "font-size": 10, "text-anchor": "middle",
        x: L.mode === "horizontal" ? (e.x1 + e.x2) / 2 : (e.x1 + e.x2) / 2 + 16,
        y: L.mode === "horizontal" ? (e.y1 + e.y2) / 2 - 6 : (e.y1 + e.y2) / 2 });
      lt.textContent = e.label; svg.append(lt);
    }
    return { e, path };
  });
  const nodeEls = new Map();
  L.nodes.forEach(nd => {
    const g = svgEl("g", { class: "node" + (nd.n.risk ? " risk" : ""), transform: `translate(${nd.x},${nd.y})`,
      tabindex: 0, role: "button" });
    g.setAttribute("aria-label", nd.n.label);
    g.append(svgEl("rect", { width: L.W, height: L.H, rx: 8 }));
    nd.lines.forEach((ln, i) => {
      const t = svgEl("text", { x: 8, y: nd.lines.length > 1 ? 16 + i * 14 : L.H / 2 + 4, "font-size": L.FS });
      t.textContent = ln; g.append(t);
    });
    const tip = svgEl("title", {}); tip.textContent = nd.n.label; g.append(tip);
    const pick = () => {
      nodeEls.forEach(m => m.classList.remove("focus", "dim"));
      edgeEls.forEach(o => o.path.classList.remove("hi", "dim"));
      g.classList.add("focus");
      const connected = new Set([nd.key]), hiEdges = new Set();
      for (const dir of ["a", "b"]) {
        const q = [nd.key];
        while (q.length) {
          const cur = q.shift();
          edgeEls.forEach((o, i) => {
            const ea = o.e.a[0] + "|" + o.e.a[1], eb = o.e.b[0] + "|" + o.e.b[1];
            const from = dir === "a" ? ea : eb, to = dir === "a" ? eb : ea;
            if (from === cur && !hiEdges.has(i)) { hiEdges.add(i);
              if (!connected.has(to)) { connected.add(to); q.push(to); } }
          });
        }
      }
      nodeEls.forEach((m, k) => { if (!connected.has(k)) m.classList.add("dim"); });
      edgeEls.forEach((o, i) => { if (hiEdges.has(i)) o.path.classList.add("hi"); else o.path.classList.add("dim"); });
      showNodePanel(nd.n.detail);
    };
    g.addEventListener("click", pick);
    g.addEventListener("keydown", ev => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); pick(); } });
    svg.append(g); nodeEls.set(nd.key, g);
  });
  showNodePanel(defaultPanel(rep));
}

// redraw on window resize (mode and widths depend on the window, not only on data)
let resizeTimer;
window.addEventListener("resize", () => {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => { if (!$("screen-graph").hidden && state.report) renderGraph(); }, 150);
});

// testing hook: the pure layout function, the layouts it consumes, and the report they use
window.RDLAYOUT = { riskLayout, blockerLayout, computeGraphLayout, report: () => state.report };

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
  $("cypher-text").textContent = m.risk_graph_query || m.hidden_risk_query;
  const rows = m.risk_graph || m.hidden_risk_paths || [];
  const t = $("cypher-rows"); t.replaceChildren();
  if (rows.length) {
    const keys = Object.keys(rows[0]);
    const head = el("tr"); keys.forEach(k => head.append(el("th", k))); t.append(head);
    rows.forEach(r => { const tr = el("tr"); keys.forEach(k => tr.append(el("td", String(r[k])))); t.append(tr); });
  }
  panel.hidden = false;
});

function renderPresets() {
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
        } else { const tr = el("tr"); tr.append(el("td", "no rows")); t.append(tr); }
        $("preset-result").hidden = false;
      } catch (e) { fail(String(e.message || e)); }
    });
    box.append(b);
  });
}

/* ---------- fix ---------- */
function renderFix() {
  const rep = state.report; if (!rep) return;
  const rs = risks(rep);
  renderRiskPicker($("fix-risk-picker"), rs, () => renderFix());
  const r = currentRisk(rep);
  const has = r && r.remediation;
  $("fix-none").hidden = !!has;
  $("fix-body").hidden = !has;
  if (!has) return;
  const decl = rep.items.find(i => i.id === r.rejected_declaration.qid);
  $("fix-old").textContent = decl ? decl.query : "";
  $("fix-new").textContent = r.remediation.fixed_constraint;
  $("prove-result").hidden = true; $("recheck-result").hidden = true; $("btn-patch").hidden = true;
}

$("btn-prove").addEventListener("click", async () => {
  const r = currentRisk(state.report);
  const box = $("prove-result"); box.replaceChildren(el("p", "Running in an empty in-memory database…"));
  box.hidden = false;
  try {
    const proof = await backend.prove(r.label, r.property);
    box.replaceChildren(
      el("h3", `Engine proof — ${r.label}.${r.property}`),
      el("p", "Without the constraint: " + proof.without_constraint),
      el("p", "With the constraint: " + proof.with_constraint));
  } catch (e) { box.replaceChildren(el("p", String(e.message || e), "error-text")); }
});

$("btn-recheck").addEventListener("click", async () => {
  const r = currentRisk(state.report);
  const box = $("recheck-result"); box.replaceChildren(el("p", "Applying the fix to a temporary copy and re-running…"));
  box.hidden = false;
  try {
    const res = await backend.recheck(state.job || "recorded", r.label, r.property);
    if (!res.applied) { box.replaceChildren(el("p", res.reason || "nothing to re-check")); return; }
    const b = res.before, a = res.after;
    const lines = [el("h3", "Re-check on a temporary copy"),
      el("p", `Rejected: ${b.planning.REJECTED} → ${a.planning.REJECTED} · hidden risks: ${b.hidden_risks} → ${a.hidden_risks}`)];
    const dR = a.planning.REJECTED - b.planning.REJECTED, dH = a.hidden_risks - b.hidden_risks;
    let verdict;
    if (dH < 0 && dR < 0) verdict = `The ${res.risk.label}.${res.risk.property} risk is gone and one fewer rejection remains.`;
    else if (dH < 0) verdict = `The ${res.risk.label}.${res.risk.property} risk is gone.`;
    else if (dR < 0) verdict = "One fewer rejection remains; the hidden risk count is unchanged.";
    else verdict = "No change in rejections or hidden risks — see the patch for what was applied.";
    lines.push(el("p", verdict + " Numbers from the real re-run.", "loc"));
    box.replaceChildren(...lines);
    state.patch = res.patch;
    $("btn-patch").hidden = false;
  } catch (e) { box.replaceChildren(el("p", String(e.message || e), "error-text")); }
});

function download(text, name) {
  const blob = new Blob([text], { type: "text/plain" });
  const a = el("a"); a.href = URL.createObjectURL(blob); a.download = name;
  document.body.append(a); a.click(); a.remove(); URL.revokeObjectURL(a.href);
}
$("btn-patch").addEventListener("click", () => { if (state.patch) download(state.patch, "relate-doctor-fix.patch"); });

$("btn-migrate").addEventListener("click", async () => {
  const box = $("migrate-result"); box.replaceChildren(el("p", "Rewriting a temporary copy and re-checking it…"));
  box.hidden = false;
  try {
    const res = await backend.migrate(state.job || "recorded");
    if (!res.patch) { box.replaceChildren(el("p", "No verified rewrite can be placed in these files automatically.")); return; }
    const b = res.before, a = res.after;
    const lines = [el("p", `Rejected: ${b.planning.REJECTED} → ${a.planning.REJECTED} · guarantees lost: ` +
        `${b.lost_guarantees} → ${a.lost_guarantees}`, "risk-summary"),
      el("p", `${count(res.applied.length, "rewrite", "rewrites")} in ${count(res.files.length, "file", "files")}. ` +
        "Apply inside the project folder with: git apply relate-migration.patch. " + res.note, "loc")];
    if (res.manual.length)
      lines.push(el("p", "By hand: " + res.manual.map(m => `${m.file}:${m.line} (${m.reason})`).join("; "), "warn"));
    const button = el("button", "Download patch", "secondary");
    button.addEventListener("click", () => download(res.patch, "relate-migration.patch"));
    lines.push(button, el("pre", res.patch));
    box.replaceChildren(...lines);
  } catch (e) { box.replaceChildren(el("p", String(e.message || e), "error-text")); }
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
