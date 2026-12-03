// 검색만 평가: 정답 근거 ID가 검색 결과 안에 들어오는지 (생성 없이)
// 실행: node scripts/eval-retrieval.mjs <gemini|workers> [--expand] [--refs]
// 결과: results/retrieval-report-<제공자>[-expand][-refs].json
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { makeAI, decodeVectors } from "../src/ai.mjs";
import { buildBm25, buildRefs, search, expandQuery, aliasMap } from "../src/retrieve.mjs";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
if (existsSync(join(ROOT, ".dev.vars"))) process.loadEnvFile(join(ROOT, ".dev.vars"));
const provider = process.argv[2] || "gemini";
const EXPAND = process.argv.includes("--expand"), REFS = process.argv.includes("--refs");
const ai = makeAI({ provider, geminiKey: process.env.GEMINI_API_KEY });
const read = (p) => JSON.parse(readFileSync(join(ROOT, p), "utf8"));
const chunks = read("data/chunks.json"), index = read(`data/${ai.index}`), testset = read("data/testset.json");
const ctx = { chunks, vectors: decodeVectors(index.vectors, index.count, index.dim), bm25: buildBm25(chunks), refs: REFS ? buildRefs(chunks) : null };

const alias = aliasMap(chunks); // 120자 청크: 정답 조문 ID → 그 조문이 든 청크 ID
const cid = (id) => alias.get(id) || id;
const rows = [];
let need = 0, hit = 0;
for (const q of testset) {
  const x = EXPAND ? await expandQuery(q.question, ai.generate, chunks) : { ids: [], terms: "" };
  const query = x.terms ? `${q.question}\n검색어: ${x.terms}` : q.question;
  const [v] = await ai.embed([query], "query");
  const r = search(ctx, v, query, { extraIds: x.ids });
  const all = r.results.map((y) => y.id);
  need += q.expected_ids.length;
  hit += q.expected_ids.filter((id) => all.includes(cid(id))).length;
  rows.push({ id: q.id, rank: Object.fromEntries(q.expected_ids.map((id) => [id, all.indexOf(cid(id)) + 1 || null])), topCos: r.topCos, expansion: x, n: all.length });
}
const summary = { provider, model: index.model, expand: EXPAND, refs: REFS, hit: `${hit}/${need}`, target: `${Math.ceil(need * 0.85)}/${need} (85%)` };
writeFileSync(join(ROOT, "results", `retrieval-report-${provider}${EXPAND ? "-expand" : ""}${REFS ? "-refs" : ""}.json`), JSON.stringify({ summary, rows }, null, 1));
console.table(rows.map((r) => ({ Q: r.id, rank: JSON.stringify(r.rank), topCos: r.topCos })));
console.log(summary);
