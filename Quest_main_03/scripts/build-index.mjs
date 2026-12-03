// data/chunks.json → 임베딩 → data/index-<제공자>.json
// 실행: node scripts/build-index.mjs gemini   (.dev.vars의 GEMINI_API_KEY)
//       node scripts/build-index.mjs workers  (npm run ai-proxy 실행 중일 때)
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { makeAI, encodeVectors } from "../src/ai.mjs";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
if (existsSync(join(ROOT, ".dev.vars"))) process.loadEnvFile(join(ROOT, ".dev.vars"));
const provider = process.argv[2] || "gemini";
const ai = makeAI({ provider, geminiKey: process.env.GEMINI_API_KEY });
const chunks = JSON.parse(readFileSync(join(ROOT, "data", "chunks.json"), "utf8"));
const t0 = Date.now();
const vectors = await ai.embed(chunks.map((c) => c.text), "document");
writeFileSync(join(ROOT, "data", ai.index), JSON.stringify({ model: ai.embedModel, dim: ai.embedDim, built: new Date().toISOString(), count: chunks.length, ids: chunks.map((c) => c.id), vectors: encodeVectors(vectors, ai.embedDim) }));
console.log(`${ai.index}: ${vectors.length}개 · ${ai.embedDim}차원 · ${((Date.now() - t0) / 1000).toFixed(1)}초`);
