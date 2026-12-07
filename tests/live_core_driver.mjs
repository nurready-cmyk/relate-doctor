// Node driver for the live page's planner logic, using the vendored WebAssembly engine.
import { readFileSync } from "node:fs";
import init, { RelateDb } from "../third_party/relate-wasm/relate.js";
import { planQuery, replanRecorded, buildRiskGraph, parseDeclaration } from "../scripts/live_demo/live-core.js";
await init({ module_or_path: readFileSync(new URL("../third_party/relate-wasm/relate_bg.wasm", import.meta.url)) });
const win = {}; new Function("window", readFileSync(new URL("../docs/demo/data.js", import.meta.url), "utf8"))(win);
const rec = win.RECORDED;
const all = replanRecorded(RelateDb, rec);
const cases = {
  original: "CREATE CONSTRAINT ON (o:Order) ASSERT o.id IS UNIQUE",
  fixed: "CREATE CONSTRAINT order_id IF NOT EXISTS FOR (o:Order) REQUIRE o.id IS UNIQUE",
  unused: "CREATE CONSTRAINT ON (z:Zebra) ASSERT z.stripe IS UNIQUE",
  junk: "MATCH (n) DETACH DELETE n",
  commented: "// CREATE CONSTRAINT ON (o:Order) ASSERT o.id IS UNIQUE",
};
console.log(JSON.stringify({
  total: all.total, same: all.same, diffs: all.rows.filter(r => !r.same).map(r => [r.id, r.recorded, r.live]),
  graph: Object.fromEntries(Object.entries(cases).map(([k, text]) => {
    const g = buildRiskGraph(RelateDb, rec, text);
    return [k, { state: g.state, status: g.declaration.status, rows: g.rows }];
  })),
  parsed: JSON.parse(process.argv[2] || "[]").map(parseDeclaration),
  profile: planQuery(RelateDb, "PROFILE MATCH (n) RETURN n").status,
  explainPrefixed: planQuery(RelateDb, "EXPLAIN MATCH (n:User) RETURN n;").status,
  empty: planQuery(RelateDb, "  ;").status,
  oldSyntax: planQuery(RelateDb, "CREATE CONSTRAINT ON (o:Order) ASSERT o.id IS UNIQUE").status,
}));
