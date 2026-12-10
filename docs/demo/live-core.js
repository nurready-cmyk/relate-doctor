// Planner gate for the browser (and Node tests). Mirrors relate_doctor/explain_gate.py:
// a query is only ever planned with EXPLAIN; PROFILE would execute it, so it needs review.
export const PLAN_BUILT = "PLAN_BUILT", REJECTED = "REJECTED", REVIEW_REQUIRED = "REVIEW_REQUIRED";

export function planQuery(RelateDb, query) {
  let s = String(query).trim().replace(/;+\s*$/, "");
  const m = /^\s*(EXPLAIN|PROFILE)\b/i.exec(s);
  if (m && m[1].toUpperCase() === "PROFILE")
    return { status: REVIEW_REQUIRED, message: "PROFILE executes the query; Relate Doctor only plans (EXPLAIN).", warnings: [] };
  if (m) s = s.slice(m[0].length).trimStart();
  if (!s) return { status: REVIEW_REQUIRED, message: "Empty query.", warnings: [] };
  const db = new RelateDb();               // fresh in-memory database: nothing carries over
  let env;
  try {
    env = JSON.parse(db.execute("EXPLAIN " + s, null));
  } catch (e) {                            // a wasm trap: report it, never treat it as success
    return { status: REVIEW_REQUIRED, message: "Engine trap: " + (e && e.message ? e.message : e), warnings: [] };
  }
  if (env.error) {
    const msg = String(env.error).replace(/\s+/g, " ").replace("EXPLAIN ", "").slice(0, 400);
    return { status: REJECTED, message: msg, warnings: [] };
  }
  const warnings = (env.notifications || []).map(n => (n.code || "").split(".").pop() + (n.description ? ": " + n.description : ""));
  return { status: PLAN_BUILT, message: "The planner built a plan. This does not prove the query returns the same results as on Neo4j.", warnings };
}

// Re-plan the recorded queries; compare with what the recorded (Python, Relate 1.4.0) run said.
export function replanRecorded(RelateDb, recorded) {
  const items = recorded.report.items.filter(i => i.query !== null);
  const rows = items.map(it => {
    const live = planQuery(RelateDb, it.query);
    return { id: it.id, locations: it.locations, recorded: it.status, live: live.status, message: live.message, same: live.status === it.status };
  });
  return { rows, total: rows.length, same: rows.filter(r => r.same).length };
}

// Blank out comments and literal contents, so a declaration is never read from inside them.
// Mirrors relate_doctor/hidden_risk.py (_sanitize, parse_constraint); parity is tested.
const QUOTED = /`[A-Za-z_][A-Za-z0-9_]*`(?!`)/y;
function sanitize(text) {
  const out = text.split("");
  let i = 0, quote = null;
  const blank = (a, b) => { for (let k = a; k < b; k++) if (text[k] !== "\n") out[k] = " "; };
  while (i < text.length) {
    const c = text[i];
    if (quote) {
      if (c === "\\" && i + 1 < text.length) { out[i] = out[i + 1] = " "; i++; }
      else if (c === quote) quote = null;
      else out[i] = " ";
    } else if (c === "`" && (QUOTED.lastIndex = i, QUOTED.exec(text))) {
      out[i] = out[QUOTED.lastIndex - 1] = " "; i = QUOTED.lastIndex; continue;   // `User` is User
    } else if (c === "'" || c === '"' || c === "`") quote = c;
    else if (text.startsWith("//", i)) { let j = text.indexOf("\n", i); j = j < 0 ? text.length : j; blank(i, j); i = j; continue; }
    else if (text.startsWith("/*", i)) { let j = text.indexOf("*/", i + 2); j = j < 0 ? text.length : j + 2; blank(i, j); i = j; continue; }
    i++;
  }
  return out.join("");
}

const OLD_DECL = /\bCREATE\s+CONSTRAINT(?:\s+(?:\$?[A-Za-z_]\w*|`[^`]*`))?\s+ON\s*\(\s*(?<v>[A-Za-z_]\w*)\s*:\s*(?<label>[A-Za-z_]`?[\w`]*)\s*\)\s*ASSERT\s*(?:\(\s*)?\b\k<v>\s*\.\s*(?<prop>[A-Za-z_]`?[\w`]*)(?:\s*\))?\s+IS\s+UNIQUE\b/i;
const NEW_DECL = /\bCREATE\s+CONSTRAINT(?:\s+(?:\$?[A-Za-z_]\w*|`[^`]*`))?(?:\s+IF\s+NOT\s+EXISTS)?\s+FOR\s*\(\s*(?<v>[A-Za-z_]\w*)\s*:\s*(?<label>[A-Za-z_]`?[\w`]*)\s*\)\s*REQUIRE\s*(?:\(\s*)?\b\k<v>\s*\.\s*(?<prop>[A-Za-z_]`?[\w`]*)(?:\s*\))?\s+IS\s+UNIQUE\b/i;

export function parseDeclaration(text) {
  const q = sanitize(String(text));
  const clean = s => s.replace(/^`+|`+$/g, "");
  for (const [re, syntax] of [[OLD_DECL, "neo4j_4x"], [NEW_DECL, "cypher25"]]) {
    const m = re.exec(q);
    if (m) return { label: clean(m.groups.label), property: clean(m.groups.prop), syntax };
  }
  return null;
}

// Runs one of OUR statements; project and visitor text only ever travel as parameter values.
function run(db, statement, params) {
  const env = JSON.parse(db.execute(statement, params ? JSON.stringify(params) : null));
  if (env.error) throw new Error("graph statement failed: " + env.error);
  return env.rows;
}

// Load a project's key graph into an in-memory Relate database and ask it the same Cypher the
// Python tool asks its store. Project text only ever travels as parameter values.
function riskRows(RelateDb, g, cypher) {
  const props = [...new Map([...g.decls, ...g.usages].map(x => [x.label + "\u0000" + x.property, [x.label, x.property]])).values()];
  const db = new RelateDb();
  run(db, "UNWIND $f AS p CREATE (:File {path:p})", { f: [...new Set(g.contains.map(c => c.p))] });
  run(db, "UNWIND $q AS x CREATE (:Query {qid:x.qid, text:x.text, status:x.status})", { q: g.queries });
  run(db, "UNWIND $c AS x MATCH (f:File {path:x.p}), (q:Query {qid:x.qid}) CREATE (f)-[:CONTAINS {line:x.line}]->(q)", { c: g.contains });
  run(db, "UNWIND $p AS x MERGE (:Property {label:x[0], name:x[1]})", { p: props });
  run(db, "UNWIND $d AS x MERGE (c:Constraint {type:'UNIQUENESS', label:x.label, name:x.property})", { d: g.decls });
  run(db, "UNWIND $d AS x MATCH (q:Query {qid:x.qid}), (c:Constraint {type:'UNIQUENESS', label:x.label, name:x.property}) CREATE (q)-[:DECLARES]->(c)", { d: g.decls });
  run(db, "UNWIND $d AS x MATCH (c:Constraint {type:'UNIQUENESS', label:x.label, name:x.property}), (p:Property {label:x.label, name:x.property}) MERGE (c)-[:ON]->(p)", { d: g.decls });
  run(db, "UNWIND $u AS x MATCH (q:Query {qid:x.qid}), (p:Property {label:x.label, name:x.property}) CREATE (q)-[:USES_KEY {how:x.how, line:x.line}]->(p)",
      { u: g.usages.map(u => ({ qid: u.qid, label: u.label, property: u.property, how: u.how, line: u.locations[0].line || 0 })) });
  return run(db, cypher, null);
}

// The demo project's graph, with the visitor's uniqueness declaration in place of the project's own.
export function buildRiskGraph(RelateDb, recorded, declarationText) {
  const inputs = recorded.riskInputs, byId = Object.fromEntries(recorded.report.items.map(i => [i.id, i]));
  const editQid = recorded.report.migration_map.hidden_risks[0].rejected_declaration.qid;
  const parsed = parseDeclaration(declarationText);
  const live = planQuery(RelateDb, declarationText);
  const decls = inputs.declarations.filter(d => d.qid !== editQid);
  if (parsed) decls.push({ qid: editQid, label: parsed.label, property: parsed.property });
  const usages = inputs.usages;
  const qids = [...new Set([editQid, ...decls.map(d => d.qid), ...usages.map(u => u.qid)])];
  const file = loc => loc.file.split("#")[0];
  const queries = qids.map(qid => qid === editQid
    ? { qid, text: String(declarationText), status: live.status }
    : { qid, text: byId[qid].query, status: planQuery(RelateDb, byId[qid].query).status });
  const contains = qids.flatMap(qid => byId[qid].locations.map(l => ({ p: file(l), qid, line: l.line || 0 })));
  const cypher = recorded.report.migration_map.risk_graph_query;
  const rows = riskRows(RelateDb, { queries, contains, decls, usages }, cypher);

  const mine = rows.filter(r => r.decl_qid === editQid);
  const using = parsed ? new Set(usages.filter(u => u.label === parsed.label && u.property === parsed.property).map(u => u.qid)).size : 0;
  // Fail closed: an empty result only means "no risk" when the declaration was understood and planned.
  const state = !parsed || live.status === REVIEW_REQUIRED ? "NOT_ANALYSED"
    : mine.length ? "AT_RISK"
    : live.status === PLAN_BUILT ? "DECLARED"
    : using ? "COVERED_ELSEWHERE" : "NO_USAGE";
  return { state, parsed, declaration: live, rows: mine, cypher, using };
}

// ---------- key usages: a port of relate_doctor/hidden_risk.py (find_key_usages); parity is tested ----------
const LABELS = String.raw`(?<labels>[A-Za-z_]\w*(?:\s*[:&]\s*[A-Za-z_]\w*)*)`;
const NODE_PROPS = new RegExp(String.raw`\(\s*(?<var>[A-Za-z_]\w*)?\s*:\s*` + LABELS + String.raw`\s*\{`, "g");
const NODE_BARE = new RegExp(String.raw`\(\s*(?<var>[A-Za-z_]\w*)?\s*:\s*` + LABELS + String.raw`\s*(?:\)|(?=WHERE\b))`, "gi");
const PROP_KEY = /(?<prop>[A-Za-z_]`?[\w`]*)\s*:/g;
const CLAUSE = /\b(MATCH|MERGE|CREATE|OPTIONAL\s+MATCH)\b/gi;
const WHERE_SET = /\b(WHERE|SET)\b/gi;
const ANY_CLAUSE = /\b(OPTIONAL\s+MATCH|MATCH|MERGE|CREATE|WHERE|SET|RETURN|WITH|UNWIND|ORDER\s+BY|DETACH\s+DELETE|DELETE|REMOVE|CALL|LOAD\s+CSV|FOREACH|FINISH|SHOW)\b/gi;
const VAR_PROP = /\b(?<var>[A-Za-z_]\w*)\s*\.\s*(?<prop>[A-Za-z_]`?[\w`]*)\b/g;
const ANY_CONSTRAINT = /\bCREATE\s+CONSTRAINT\b/i;
const IDENT = /^[A-Za-z_][A-Za-z0-9_]*$/;
const NODE_KEY_DECL = /\bCREATE\s+CONSTRAINT(?:\s+(?!ON\b|FOR\b|IF\b)(?:\$?[A-Za-z_]\w*|`[^`]*`))?(?:\s+IF\s+NOT\s+EXISTS)?\s+(?:ON|FOR)\s*\(\s*(?<v>[A-Za-z_]\w*)\s*:\s*(?<label>[A-Za-z_]\w*)\s*\)\s*(?:ASSERT|REQUIRE)\s*(?:\(\s*)?\k<v>\s*\.\s*(?<prop>[A-Za-z_]\w*)(?:\s*\))?\s+IS\s+NODE\s+KEY\b/i;

const unquote = s => s.replace(/^`+|`+$/g, "");
const all = (re, text, from = 0) => { const r = new RegExp(re.source, re.flags.includes("g") ? re.flags : re.flags + "g"); r.lastIndex = from; const out = []; let m; while ((m = r.exec(text))) { out.push(m); if (m[0] === "") r.lastIndex++; } return out; };
const splitLabels = t => [...new Set(t.split(/[:&]/).map(x => x.trim()))].sort();

function clauseAt(masked, pos) {
  let how = "MATCH";
  for (const m of all(CLAUSE, masked.slice(0, pos))) { const k = m[1].toUpperCase(); how = k.startsWith("MATCH") || k.startsWith("OPTIONAL") ? "MATCH" : k; }
  return how;
}

function topLevelMap(masked, start) {
  let out = "", depth = 0;
  for (const c of masked.slice(start)) {
    if (depth === 0 && c === "}") break;
    if ("{[(".includes(c)) depth++; else if ("}])".includes(c)) depth--;
    out += depth === 0 ? c : " ";
  }
  return out;
}

export function findKeyUsages(query) {
  const masked = sanitize(String(query));
  const usages = [], unresolved = [], bindings = new Map();
  const bind = (v, labels) => { if (!bindings.has(v)) bindings.set(v, new Set()); bindings.get(v).add(labels.join("\u0000")); };
  for (const m of all(NODE_PROPS, masked)) {
    const v = m.groups.var, labels = splitLabels(m.groups.labels);
    if (v) bind(v, labels);
    const how = clauseAt(masked, m.index);
    for (const pk of all(PROP_KEY, topLevelMap(masked, m.index + m[0].length)))
      labels.forEach(label => usages.push({ label, property: unquote(pk.groups.prop), how }));
  }
  for (const m of all(NODE_BARE, masked)) if (m.groups.var) bind(m.groups.var, splitLabels(m.groups.labels));
  const bounds = all(ANY_CLAUSE, masked).map(m => m.index);
  for (const ws of all(WHERE_SET, masked)) {
    const end = ws.index + ws[0].length;
    const segEnd = bounds.find(b => b >= end) ?? masked.length;
    for (const vp of all(VAR_PROP, masked.slice(0, segEnd), end)) {
      const v = vp.groups.var, prop = unquote(vp.groups.prop), written = bindings.get(v);
      if (written === undefined) continue;
      if (written.size !== 1) { unresolved.push("AMBIGUOUS_VARIABLE:" + v); continue; }
      [...written][0].split("\u0000").forEach(label => usages.push({ label, property: prop, how: ws[1].toUpperCase() }));
    }
  }
  const seen = new Set();
  return { usages: usages.filter(u => { const k = u.label + "\u0000" + u.property + "\u0000" + u.how; return seen.has(k) ? false : seen.add(k); }), unresolved };
}

export function suggestFixedConstraint(label, property) {
  if (!IDENT.test(label) || !IDENT.test(property)) return null;
  return `CREATE CONSTRAINT ${label.toLowerCase()}_${property} IF NOT EXISTS FOR (n:${label}) REQUIRE n.${property} IS UNIQUE`;
}

// Split Cypher text into statements on ";" outside strings and comments; keep the line of each.
export function splitStatements(text) {
  const src = String(text), masked = sanitize(src), out = [];
  let start = 0;
  const push = end => {
    const m = masked.slice(start, end), lead = m.length - m.trimStart().length;   // comments are blank in m
    if (m.trim()) out.push({ query: src.slice(start + lead, end).trim(), line: src.slice(0, start + lead).split("\n").length });
  };
  for (let i = 0; i < masked.length; i++) if (masked[i] === ";") { push(i); start = i + 1; }
  push(src.length);
  return out;
}

export const OWN_LIMITS = { statements: 300, bytes: 1024 * 1024 };

// Check the visitor's own Cypher: plan every statement, then ask the Relate graph which uniqueness
// declarations were rejected while accepted queries still use the same key.
export function checkOwn(RelateDb, files, cypher) {
  const items = [], notes = [];
  let bytes = 0;
  for (const f of files) {
    bytes += f.text.length;
    if (bytes > OWN_LIMITS.bytes) { notes.push(`Stopped at ${f.name}: more than 1 MB of text. Use the command-line tool for large projects.`); break; }
    for (const st of splitStatements(f.text)) {
      if (items.length >= OWN_LIMITS.statements) { notes.push(`Only the first ${OWN_LIMITS.statements} statements were checked. Use the command-line tool for the rest.`); break; }
      const v = planQuery(RelateDb, st.query);
      items.push({ id: "q" + (items.length + 1), query: st.query, status: v.status, message: v.message, warnings: v.warnings, locations: [{ file: f.name, line: st.line }] });
    }
    if (items.length >= OWN_LIMITS.statements) break;
  }
  const decls = [], review = [], usages = [];
  for (const it of items) {
    const d = parseDeclaration(it.query);
    if (d) decls.push({ qid: it.id, status: it.status, label: d.label, property: d.property, syntax: d.syntax });
    else if (it.status === PLAN_BUILT) {
      const k = NODE_KEY_DECL.exec(sanitize(it.query));
      if (k) decls.push({ qid: it.id, status: it.status, label: k.groups.label, property: k.groups.prop, syntax: "node_key" });
    }
    if (!d && it.status === REJECTED && ANY_CONSTRAINT.test(sanitize(it.query)))
      review.push({ qid: it.id, locations: it.locations, reason: "constraint form not analysed here (composite, node key, existence); the command-line tool checks more forms" });
  }
  for (const it of items) {
    if (it.status !== PLAN_BUILT) continue;
    const r = findKeyUsages(it.query);
    r.unresolved.forEach(reason => review.push({ qid: it.id, locations: it.locations, reason: `usage of a key could not be resolved (${reason})` }));
    r.usages.filter(u => ["CREATE", "MERGE", "MATCH", "WHERE", "SET"].includes(u.how))
      .forEach(u => usages.push({ qid: it.id, locations: it.locations, ...u }));
  }
  const used = new Set([...decls.map(d => d.qid), ...usages.map(u => u.qid)]);
  const g = {
    queries: items.filter(it => used.has(it.id)).map(it => ({ qid: it.id, text: it.query, status: it.status })),
    contains: items.filter(it => used.has(it.id)).map(it => ({ p: it.locations[0].file, qid: it.id, line: it.locations[0].line })),
    decls, usages,
  };
  const rows = g.queries.length ? riskRows(RelateDb, g, cypher) : [];
  const keys = [...new Map(rows.map(r => [r.label + "\u0000" + r.property, r])).values()];
  const risks = keys.map(k => {
    const mine = rows.filter(r => r.label === k.label && r.property === k.property);
    const fix = suggestFixedConstraint(k.label, k.property);
    return { label: k.label, property: k.property, rows: mine, fix, fixVerdict: fix ? planQuery(RelateDb, fix) : null };
  });
  const counts = { PLAN_BUILT: 0, REJECTED: 0, REVIEW_REQUIRED: 0 };
  items.forEach(it => counts[it.status]++);
  return { items, counts, risks, review, notes, cypher };
}
