// Node driver for the live page's own-Cypher check, using the vendored WebAssembly engine.
import { readFileSync } from "node:fs";
import init, { RelateDb } from "../third_party/relate-wasm/relate.js";
import { findKeyUsages, checkOwn, splitStatements, codeLiterals, mergeKeys, declaredKey, UNPROTECTED_QUERY } from "../scripts/live_demo/live-core.js";
await init({ module_or_path: readFileSync(new URL("../third_party/relate-wasm/relate_bg.wasm", import.meta.url)) });
const win = {}; new Function("window", readFileSync(new URL("../docs/demo/data.js", import.meta.url), "utf8"))(win);
const input = JSON.parse(readFileSync(0, "utf8"));
const own = checkOwn(RelateDb, input.files, win.RECORDED.report.migration_map.risk_graph_query);
const project = checkOwn(RelateDb, input.project, win.RECORDED.report.migration_map.risk_graph_query);
console.log(JSON.stringify({
  literals: input.literals.map(([src, kind]) => codeLiterals(src, kind).map(l => [l.text, l.line, l.dynamic])),
  project: { counts: project.counts, risks: project.risks.map(r => ({ key: `${r.label}.${r.property}`,
             deps: [...new Set(r.rows.map(x => `${x.file}:${x.line}`))].sort() })) },
  usages: input.queries.map(q => findKeyUsages(q)),
  merge: input.queries.map(q => mergeKeys(q)),
  declared: input.queries.map(q => declaredKey(q)),
  unprotectedQuery: UNPROTECTED_QUERY,
  ownUndeclared: own.undeclared.map(u => [u.label, u.properties, u.queries.map(q => q.qid), u.fix, u.fixVerdict && u.fixVerdict.status]),
  split: splitStatements(input.files[0].text).map(s => s.line),
  own: { counts: own.counts, review: own.review.map(r => r.qid), notes: own.notes,
         risks: own.risks.map(r => ({ key: `${r.label}.${r.property}`, qids: [...new Set(r.rows.map(x => x.qid))], hows: r.rows.map(x => x.how), fix: r.fix, fixStatus: r.fixVerdict && r.fixVerdict.status })) },
}));
