// 검색만 평가: 정답 근거 ID가 top 10(코사인) / 하이브리드 안에 들어오는지
// 실행: node rag/eval-retrieval.mjs [workers|gemini]   → rag/data/retrieval-report-<제공자>.json
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import * as workers from "./ai.mjs";
import * as gemini from "./gemini-embed.mjs";
import { buildBm25, search, expandQuery, buildRefs } from "./retrieve.mjs";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
if (existsSync(join(ROOT, ".env"))) process.loadEnvFile(join(ROOT, ".env"));
const read = (p) => JSON.parse(readFileSync(join(ROOT, "rag", p), "utf8"));

const chunks = read("data/chunks.json");
const PROVIDER = process.argv[2] || "workers";
const EXPAND = process.argv.includes("--expand");
const REFS = process.argv.includes("--refs");
const index = read(PROVIDER === "gemini" ? "data/index-gemini.json" : "data/index.json");
const dim = index.dim;
const testset = read("testset.json");
const vectors = PROVIDER === "gemini" ? gemini.decodeVectors(index.vectors, index.count) : workers.decodeVectors(index.vectors, index.count, dim);
const ctx = { chunks, vectors, bm25: buildBm25(chunks), refs: REFS ? buildRefs(chunks) : null };

const questions = testset.map((q) => q.question);
const expansions = [];
for (const q of questions) expansions.push(EXPAND ? await expandQuery(q, workers.generate, chunks) : { ids: [], terms: "" });
const queries = questions.map((q, i) => (expansions[i].terms ? `${q}
검색어: ${expansions[i].terms}` : q));
const qVecs = PROVIDER === "gemini" ? await gemini.embed(queries, "RETRIEVAL_QUERY") : await workers.embed(queries);
const rows = [];
let need = 0, hitCos = 0, hitHyb = 0;
for (const [n, q] of testset.entries()) {
  const r = search(ctx, qVecs[n], queries[n], { extraIds: expansions[n].ids });
  const cosIds = r.results.filter((x) => x.via === "cos").map((x) => x.id);
  const allIds = r.results.map((x) => x.id);
  const exp = q.expected_ids;
  need += exp.length;
  const hc = exp.filter((id) => cosIds.includes(id));
  const hh = exp.filter((id) => allIds.includes(id));
  hitCos += hc.length; hitHyb += hh.length;
  rows.push({
    id: q.id,
    expected: exp,
    expansion: expansions[n],
    n: allIds.length,
    rank: Object.fromEntries(exp.map((id) => [id, allIds.indexOf(id) + 1 || null])),
    topCos: r.topCos,
    weak: r.weak,
    top3: r.results.slice(0, 3).map((x) => `${x.id}(${x.cos})`),
    missing: exp.filter((id) => !allIds.includes(id)),
  });
}
const summary = { provider: PROVIDER, expand: EXPAND, refs: REFS, avgResults: +(rows.reduce((s, r) => s + r.n, 0) / rows.length).toFixed(1), model: index.model, hitCos: `${hitCos}/${need}`, hitHybrid: `${hitHyb}/${need}`, target: `${Math.ceil(need * 0.85)}/${need} (85%)` };
writeFileSync(join(ROOT, "rag", "data", `retrieval-report-${PROVIDER}${EXPAND ? "-expand" : ""}${REFS ? "-refs" : ""}.json`), JSON.stringify({ summary, rows }, null, 1));
console.table(rows.map((r) => ({ Q: r.id, rank: JSON.stringify(r.rank), topCos: r.topCos, weak: r.weak, top3: r.top3.join(" ") })));
console.log(summary);
