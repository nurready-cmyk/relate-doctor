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

// Build the demo project's key graph in an in-memory Relate database and ask it the same Cypher the
// Python tool uses. The visitor supplies the uniqueness declaration; every verdict is planned live.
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
  const props = [...new Map([...decls, ...usages].map(x => [x.label + "\u0000" + x.property, [x.label, x.property]])).values()];

  const db = new RelateDb();
  run(db, "UNWIND $f AS p CREATE (:File {path:p})", { f: [...new Set(contains.map(c => c.p))] });
  run(db, "UNWIND $q AS x CREATE (:Query {qid:x.qid, text:x.text, status:x.status})", { q: queries });
  run(db, "UNWIND $c AS x MATCH (f:File {path:x.p}), (q:Query {qid:x.qid}) CREATE (f)-[:CONTAINS {line:x.line}]->(q)", { c: contains });
  run(db, "UNWIND $p AS x MERGE (:Property {label:x[0], name:x[1]})", { p: props });
  run(db, "UNWIND $d AS x MERGE (c:Constraint {type:'UNIQUENESS', label:x.label, name:x.property})", { d: decls });
  run(db, "UNWIND $d AS x MATCH (q:Query {qid:x.qid}), (c:Constraint {type:'UNIQUENESS', label:x.label, name:x.property}) CREATE (q)-[:DECLARES]->(c)", { d: decls });
  run(db, "UNWIND $d AS x MATCH (c:Constraint {type:'UNIQUENESS', label:x.label, name:x.property}), (p:Property {label:x.label, name:x.property}) MERGE (c)-[:ON]->(p)", { d: decls });
  run(db, "UNWIND $u AS x MATCH (q:Query {qid:x.qid}), (p:Property {label:x.label, name:x.property}) CREATE (q)-[:USES_KEY {how:x.how, line:x.line}]->(p)",
      { u: usages.map(u => ({ qid: u.qid, label: u.label, property: u.property, how: u.how, line: u.locations[0].line || 0 })) });
  const cypher = recorded.report.migration_map.risk_graph_query;
  const rows = run(db, cypher, null);

  const mine = rows.filter(r => r.decl_qid === editQid);
  const using = parsed ? new Set(usages.filter(u => u.label === parsed.label && u.property === parsed.property).map(u => u.qid)).size : 0;
  // Fail closed: an empty result only means "no risk" when the declaration was understood and planned.
  const state = !parsed || live.status === REVIEW_REQUIRED ? "NOT_ANALYSED"
    : mine.length ? "AT_RISK"
    : live.status === PLAN_BUILT ? "DECLARED"
    : using ? "COVERED_ELSEWHERE" : "NO_USAGE";
  return { state, parsed, declaration: live, rows: mine, cypher, using };
}
