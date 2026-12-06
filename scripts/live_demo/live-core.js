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

// The central finding, reproduced live: the rejected declaration and the queries that still pass.
export function liveRisk(RelateDb, recorded) {
  const rk = recorded.report.migration_map.hidden_risks[0];
  if (!rk) return null;
  const byId = Object.fromEntries(recorded.report.items.map(i => [i.id, i]));
  const decl = byId[rk.rejected_declaration.qid];
  const deps = [...new Set(rk.dependent_queries.map(d => d.qid))].map(q => byId[q]);
  return { key: `${rk.label}.${rk.property}`, declaration: { item: decl, live: planQuery(RelateDb, decl.query) },
           dependents: deps.map(it => ({ item: it, live: planQuery(RelateDb, it.query) })) };
}
