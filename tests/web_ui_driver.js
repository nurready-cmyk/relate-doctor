/* Drives the real UI (served by the test server) through the full judge scenario in jsdom. */
"use strict";
const { JSDOM, VirtualConsole } = require("jsdom");

(async () => {
  const base = process.env.RD_UI_URL;
  const errors = [];
  const vc = new VirtualConsole();
  vc.on("jsdomError", e => {
    const s = String((e && (e.detail && e.detail.stack || e.stack)) || e);
    errors.push(s);
    if (!s.includes("scrollTo")) console.error("JSDOMERR", s.slice(0, 500));
  });
  vc.on("error", (...a) => errors.push(a.join(" ")));

  const html = await (await fetch(base + "/")).text();
  const appjs = await (await fetch(base + "/static/app.js")).text();
  const dom = new JSDOM(html, { url: base, runScripts: "outside-only", pretendToBeVisual: true, virtualConsole: vc });
  const token = process.env.RD_UI_TOKEN;
  dom.window.fetch = (url, opts) => fetch(new URL(url, base).href, Object.assign({}, opts, {
    headers: Object.assign({ Cookie: "rd_session=" + token }, (opts && opts.headers) || {}) }));
  dom.window.eval(appjs);

  const d = dom.window.document;
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const visible = id => !d.getElementById(id).hidden;
  const out = {};

  await sleep(300);
  out.navHiddenAtStart = !visible("main-nav");   // nav must not show before any check
  d.getElementById("btn-demo").click();
  for (let i = 0; i < 300 && !visible("screen-result"); i++) await sleep(200);
  out.resultVisible = visible("screen-result");
  out.headline = d.getElementById("result-headline").textContent;
  out.numbers = ["n-built", "n-rejected", "n-review"].map(id => d.getElementById(id).textContent);
  out.riskVisible = visible("risk-card");
  out.riskSummary = d.getElementById("risk-summary").textContent;
  out.todoCount = d.querySelectorAll("#todo-list li").length;

  // persistent nav appears after the check; hash routing works
  out.navVisible = visible("main-nav");
  d.querySelector('[data-route="graph"]').click();
  await sleep(300);
  out.hashAfterNav = dom.window.location.hash;
  out.graphNodes = d.querySelectorAll("#graph-svg .node").length;
  out.graphEdges = d.querySelectorAll("#graph-svg .edge").length;
  out.edgeLabels = d.querySelectorAll("#graph-svg .edge-label").length;
  out.defaultPanelVisible = visible("node-panel");
  out.defaultPanelTitle = d.querySelector("#node-panel h4").textContent;
  out.declNodeLabel = [...[...d.querySelectorAll("#graph-svg .node")][1].querySelectorAll("text")].map(t => t.textContent).join(" ").trim();
  out.fontSizes = [...d.querySelectorAll("#graph-svg text")].map(t => t.getAttribute("font-size")).filter(Boolean);

  // pure layout function: mode, budgets and node overlap at desktop and phone widths
  out.layoutDesktop = dom.window.eval(
    "JSON.parse(JSON.stringify(RDLAYOUT.computeGraphLayout(RDLAYOUT.riskLayout(RDLAYOUT.report()), 1048, false), (k, v) => k === 'detail' || k === 'n' ? undefined : v))");
  out.layoutPhone = dom.window.eval(
    "JSON.parse(JSON.stringify(RDLAYOUT.computeGraphLayout(RDLAYOUT.riskLayout(RDLAYOUT.report()), 375, true), (k, v) => k === 'detail' || k === 'n' ? undefined : v))");
  out.svgViewBox = d.getElementById("graph-svg").getAttribute("viewBox");
  out.usesKeyLabels = [...d.querySelectorAll("#graph-svg .edge-label")]
    .filter(t => t.textContent === "USES_KEY").length;

  d.getElementById("btn-show-cypher").click();
  await sleep(100);
  out.cypherRows = d.querySelectorAll("#cypher-rows tr").length - 1;
  out.cypherText = d.getElementById("cypher-text").textContent.slice(0, 60);

  const presets = d.querySelectorAll("#preset-list button");
  out.presetCount = presets.length;
  presets[presets.length - 1].click();
  await sleep(500);
  out.presetRows = d.querySelectorAll("#preset-rows tr").length - 1;

  d.querySelector('[data-route="fix"]').click();
  await sleep(100);
  out.fixOld = d.getElementById("fix-old").textContent;
  d.getElementById("btn-prove").click();
  for (let i = 0; i < 60 && d.getElementById("prove-result").textContent.includes("Running"); i++) await sleep(200);
  out.proveText = d.getElementById("prove-result").textContent;
  d.getElementById("btn-recheck").click();
  for (let i = 0; i < 150 && d.getElementById("recheck-result").textContent.includes("Applying"); i++) await sleep(200);
  out.recheckText = (d.querySelector("#recheck-result p") || {}).textContent || "";
  out.patchVisible = !d.getElementById("btn-patch").hidden;

  d.querySelector('[data-route="queries"]').click();
  await sleep(100);
  out.queryCards = d.querySelectorAll("#queries-list details").length;
  d.getElementById("f-status").value = "REJECTED";
  d.getElementById("f-status").dispatchEvent(new dom.window.Event("input", { bubbles: true }));
  await sleep(100);
  out.rejectedCards = d.querySelectorAll("#queries-list details").length;

  d.querySelector('[data-route="report"]').click();
  await sleep(100);
  out.reportHref = d.getElementById("dl-report").href;
  out.planHref = d.getElementById("dl-plan").href;

  // jsdom does not implement window.scrollTo; real browsers do. Filter that known limitation.
  out.errors = errors.filter(e => !e.includes("scrollTo"));
  console.log(JSON.stringify(out));
})().catch(e => { console.error("DRIVER ERROR", e); process.exit(1); });
