// chunks.json → Workers AI bge-m3 임베딩 → rag/data/index.json
// 실행: (rag/ai-proxy에서 npx wrangler dev 실행 중일 때) node rag/build-index.mjs
// 이전 Gemini 인덱스는 rag/data/index-gemini.json (실험 비교용)
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { embed, encodeVectors, EMBED_MODEL, EMBED_DIM } from "./ai.mjs";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
if (existsSync(join(ROOT, ".env"))) process.loadEnvFile(join(ROOT, ".env"));

const chunks = JSON.parse(readFileSync(join(ROOT, "rag", "data", "chunks.json"), "utf8"));
const t0 = Date.now();
const vectors = await embed(chunks.map((c) => c.text));
writeFileSync(
  join(ROOT, "rag", "data", "index.json"),
  JSON.stringify({
    model: EMBED_MODEL,
    dim: EMBED_DIM,
    built: new Date().toISOString(),
    count: chunks.length,
    ids: chunks.map((c) => c.id),
    vectors: encodeVectors(vectors, EMBED_DIM),
  }),
);
console.log(`임베딩 ${vectors.length}개 · ${EMBED_DIM}차원 · ${((Date.now() - t0) / 1000).toFixed(1)}초`);
