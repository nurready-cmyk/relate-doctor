/* Relate Doctor UI. All project data is inserted via textContent/createElement —
   never innerHTML — so query text cannot inject markup. */
"use strict";

const $ = id => document.getElementById(id);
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
$("zip-input").addEventListener("change", ev => {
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
const currentRisk = rep => risks(rep)[Math.min(state.riskIndex, risks(rep).length - 1)];

function headline(rep) {
  const p = rep.planning, nRisks = risks(rep).length, x = rep.extraction;
  if (x.static_found === 0) return "No Cypher queries found in this project.";
  if (!p.REJECTED && !p.REVIEW_REQUIRED && !nRisks) return "All clear at planning level.";
  if (p.REJECTED >= p.PLAN_BUILT && p.REJECTED > 0)
    return `${p.REJECTED} of ${rep.items.length} checks rejected — migration is at the starting line.`;
  if (nRisks && !p.REJECTED) return "Planning passed — but a hidden risk needs attention.";
  if (nRisks) return "Almost ready — but one guarantee quietly went missing.";
  return `${p.REJECTED} queries rejected — start with the blockers below.`;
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
    riskCard.hidden = true; noRisk.hidden = false;
    noRisk.textContent = "No hidden migration risks found. Honest scope: this check covers " +
      "single-property uniqueness declarations only.";
  }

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
    `The declaration was rejected, but ${r.dependent_queries.length} queries that use this key pass planning.`;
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
  if (noFix[0]) todos.push(`Replace "${noFix[0].blocker}" — ${noFix[0].queries} queries in ` +
    `${noFix[0].files} files; no automatic rewrite, see the linked documentation`);
  if (rep.extraction.dynamic_unresolved)
    todos.push(`Review ${rep.extraction.dynamic_unresolved} dynamic queries manually — the tool cannot see their text`);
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
    detail: { title: "Blocker", lines: [`${b.queries} queries · ${b.files} files`, `verified fixes: ${b.with_verified_fix}`] } }));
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
      `but ${r.dependent_queries.length} queries using this key pass planning.`,
      "Duplicate values can be written once migrated.",
      "", "Click any node for its query, file, line and engine error."] };
  }
  return { title: "How to read this", lines: ["Click a node to trace its full path.",
    "Every node and edge is a row returned by the Relate store."] };
}

function drawLayout(svg, layout, rep) {
  if (!layout.levels.length) {
    const t = svgEl("text", { x: 16, y: 30 }); t.textContent = layout.note || "Nothing to show.";
    svg.append(t); showNodePanel(defaultPanel(rep)); return;
  }
  const narrow = (svg.parentElement.clientWidth || 1000) < 800;
  // clientWidth is 0 in headless DOMs: fall back to the horizontal layout there
  narrow ? drawVertical(svg, layout, rep) : drawHorizontal(svg, layout, rep);
  showNodePanel(defaultPanel(rep));
}

function splitLabel(text, max) {
  if (text.length <= max) return [text];
  const cut = text.lastIndexOf(" ", max * 2);
  const a = text.slice(0, cut > 0 ? cut : max * 2);
  let b = text.slice(a.length).trim();
  if (b.length > max * 2 - 1) b = b.slice(0, max * 2 - 2) + "…";
  return [a, b];
}

function drawHorizontal(svg, layout, rep) {
  const W = 235, GAP = 44, ROW = 52, H = 40, FS = 13;
  const counts = layout.levels.map(l => l.length);
  const height = Math.max(...counts) * ROW + 64, width = layout.levels.length * (W + GAP) + 16;
  svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  svg.style.minWidth = width + "px";
  const pos = new Map();
  layout.levels.forEach((nodes, li) => {
    const off = (height - nodes.length * ROW) / 2 + 24;
    const th = svgEl("text", { x: li * (W + GAP) + 8, y: 18, class: "col-title", "font-size": FS });
    th.textContent = layout.titles[li]; svg.append(th);
    nodes.forEach((n, ri) => pos.set(li + "|" + ri, { x: li * (W + GAP) + 8, y: off + ri * ROW, n }));
  });
  const edgeEls = layout.edges.map(e => {
    const s = pos.get(e.a[0] + "|" + e.a[1]), t = pos.get(e.b[0] + "|" + e.b[1]);
    if (!s || !t) return null;
    const x1 = s.x + W, y1 = s.y + H / 2, x2 = t.x, y2 = t.y + H / 2;
    const path = svgEl("path", { class: "edge",
      d: `M${x1},${y1} C${x1 + GAP / 2},${y1} ${x2 - GAP / 2},${y2} ${x2},${y2}` });
    svg.append(path);
    if (e.label) {
      const lt = svgEl("text", { x: (x1 + x2) / 2 - e.label.length * 3, y: (y1 + y2) / 2 - 4, class: "edge-label", "font-size": 11 });
      lt.textContent = e.label; svg.append(lt);
    }
    return { e, path };
  }).filter(Boolean);
  buildNodes(svg, pos, W, H, edgeEls);
}

function drawVertical(svg, layout, rep) {
  const FS = 13, H = 38, ROW = H + 10, LEVEL_GAP = 56;
  const W = Math.min(Math.max((svg.parentElement.clientWidth || 380) - 20, 280), 560);
  let y = 0;
  const height = layout.levels.reduce((acc, l) => acc + l.length * ROW, 0) + layout.levels.length * LEVEL_GAP + 30;
  svg.setAttribute("viewBox", `0 0 ${W + 16} ${height}`);
  svg.style.minWidth = "0";
  const pos = new Map();
  layout.levels.forEach((nodes, li) => {
    const th = svgEl("text", { x: 8, y: y + 14, class: "col-title", "font-size": FS });
    th.textContent = layout.titles[li]; svg.append(th);
    y += 22;
    nodes.forEach((n, ri) => { pos.set(li + "|" + ri, { x: 8, y, n }); y += ROW; });
    y += LEVEL_GAP - 22;
  });
  const edgeEls = layout.edges.map(e => {
    const s = pos.get(e.a[0] + "|" + e.a[1]), t = pos.get(e.b[0] + "|" + e.b[1]);
    if (!s || !t) return null;
    const x1 = s.x + W / 2, y1 = s.y + H, x2 = t.x + W / 2, y2 = t.y;
    const path = svgEl("path", { class: "edge",
      d: `M${x1},${y1} C${x1},${y1 + 24} ${x2},${y2 - 24} ${x2},${y2}` });
    svg.append(path);
    if (e.label) {
      const lt = svgEl("text", { x: W / 2 + 10, y: (y1 + y2) / 2 + 4, class: "edge-label", "font-size": 11 });
      lt.textContent = e.label; svg.append(lt);
    }
    return { e, path };
  }).filter(Boolean);
  buildNodes(svg, pos, W, H, edgeEls);
}

function buildNodes(svg, pos, W, H, edgeEls) {
  const nodeEls = new Map();
  pos.forEach(({ x, y, n }, key) => {
    const g = svgEl("g", { class: "node" + (n.risk ? " risk" : ""), transform: `translate(${x},${y})`,
      tabindex: 0, role: "button" });
    g.setAttribute("aria-label", n.label);
    g.append(svgEl("rect", { width: W, height: H, rx: 8 }));
    const lines = n.wide ? splitLabel(n.label, 15) : [n.label.length > 34 ? n.label.slice(0, 32) + "…" : n.label];
    lines.forEach((ln, i) => {
      const t = svgEl("text", { x: 8, y: lines.length > 1 ? 16 + i * 14 : H / 2 + 4, "font-size": 13 });
      t.textContent = ln; g.append(t);
    });
    const tip = svgEl("title", {}); tip.textContent = n.label; g.append(tip);
    const pick = () => {
      nodeEls.forEach(m => m.classList.remove("focus", "dim"));
      edgeEls.forEach(o => o.path.classList.remove("hi", "dim"));
      g.classList.add("focus");
      const connected = new Set([key]), hiEdges = new Set();
      for (const dir of ["a", "b"]) {
        const q = [key];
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
      showNodePanel(n.detail);
    };
    g.addEventListener("click", pick);
    g.addEventListener("keydown", ev => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); pick(); } });
    svg.append(g); nodeEls.set(key, g);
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
