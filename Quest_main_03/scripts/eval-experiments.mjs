// 세팅 비교 실험 (exp9~13): 서버 없이 src/rag.mjs를 직접 불러 같은 14문항을 세팅만 바꿔 돌린다.
// 질문 확장 결과와 질문 임베딩은 .cache/에 저장해 모든 세팅이 같은 값을 쓴다 → 바꾼 세팅 하나만 차이가 난다.
// 실행: node scripts/eval-experiments.mjs <세팅,세팅,...> [--tag=이름] [--retrieval-only]
//   세팅: base(k=10 하이브리드) · k5 · k15 · cos(코사인만) · bm25(BM25만) · meta(메타데이터 필터) · rerank(재순위) · ollama(생성만 로컬 qwen3.5:4b) · vllm(생성만 Colab vLLM, --vllm=<ngrok 주소>)
//   예: node scripts/eval-experiments.mjs cos,bm25,base,meta,rerank --retrieval-only --tag=article
//       node scripts/eval-experiments.mjs base,k5,k15 --tag=article
// 결과: results/exp-<tag>-<세팅>.json (+ 검색만이면 results/retrieval-<tag>.json)
import { readFileSync, writeFileSync, existsSync, mkdirSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { makeAI, ollamaGenerate, openaiCompatGenerate } from "../src/ai.mjs";
import { prepare, finalize, chunkIdOf } from "../src/rag.mjs";
import { expandQuery } from "../src/retrieve.mjs";
import { makeJudge, scoreRow, summarize } from "./lib/judge-eval.mjs";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
if (existsSync(join(ROOT, ".dev.vars"))) process.loadEnvFile(join(ROOT, ".dev.vars"));
const names = (process.argv[2] || "base").split(",");
const TAG = process.argv.find((a) => a.startsWith("--tag="))?.split("=")[1] || "run";
const RETRIEVAL_ONLY = process.argv.includes("--retrieval-only");
const NO_EXPAND = process.argv.includes("--no-expand"); // 질문 확장(AI 조문 지목)을 끄고 검색 방식만 비교
const VLLM_URL = process.argv.find((a) => a.startsWith("--vllm="))?.split("=")[1] || process.env.VLLM_URL || ""; // Colab vLLM + ngrok 주소
const OLLAMA_MODEL = process.argv.find((a) => a.startsWith("--ollama="))?.split("=")[1] || "qwen3.5:4b";

export const VARIANTS = {
  base: { label: "기준: 하이브리드 · 근거 10개", opts: {} },
  k5: { label: "근거 5개", opts: { maxContext: 5 } },
  k15: { label: "근거 15개", opts: { maxContext: 15 } },
  cos: { label: "코사인만", opts: { hybrid: false } },
  bm25: { label: "BM25만", opts: { cosine: false } },
  meta: { label: "메타데이터 필터", opts: { metaFilter: true } },
  rerank: { label: "재순위(20+10 → LLM → 10)", opts: { rerank: true } },
  vllm: { label: "생성 엔진 Colab vLLM (ngrok)", opts: {}, gen: "vllm" },
  ollama: { label: `생성 엔진 로컬 Ollama ${OLLAMA_MODEL}`, opts: {}, gen: "ollama" },
};

const testset = JSON.parse(readFileSync(join(ROOT, "data", "testset.json"), "utf8"));
const chunks = JSON.parse(readFileSync(join(ROOT, "data", "chunks.json"), "utf8"));
const ai = makeAI({ provider: "gemini", geminiKey: process.env.GEMINI_API_KEY });

// ---------- 캐시: 질문 확장 · 임베딩 ----------
mkdirSync(join(ROOT, ".cache"), { recursive: true });
const CACHE = join(ROOT, ".cache", "exp-cache.json");
const cache = existsSync(CACHE) ? JSON.parse(readFileSync(CACHE, "utf8")) : { expansion: {}, embed: {} };
const save = () => writeFileSync(CACHE, JSON.stringify(cache));
const embed = async (texts, kind) => {
  const out = [];
  for (const t of texts) {
    const key = `${ai.embedModel}|${kind}|${t}`;
    if (!cache.embed[key]) { cache.embed[key] = (await ai.embed([t], kind))[0]; save(); }
    out.push(Float32Array.from(cache.embed[key]));
  }
  return out;
};
const cachedAI = { ...ai, embed };
async function expansionOf(question) {
  if (!cache.expansion[question]) { cache.expansion[question] = await expandQuery(question, ai.generate, chunks); save(); }
  return cache.expansion[question];
}

const judge = makeJudge("gemini");
const recall = (expected, ids) => expected.filter((id) => ids.includes(chunkIdOf(id))).length;
const retrievalRows = {};

for (const name of names) {
  const v = VARIANTS[name];
  if (!v) throw new Error(`알 수 없는 세팅: ${name}`);
  const gen = v.gen === "ollama" ? ollamaGenerate(OLLAMA_MODEL) : v.gen === "vllm" ? openaiCompatGenerate(VLLM_URL) : ai.generate;
  if (v.gen === "vllm" && !VLLM_URL) throw new Error("--vllm=<ngrok 주소>가 필요합니다");
  const rows = [];
  let need = 0, inPool = 0, inCtx = 0, inTop5 = 0;
  for (const q of testset) {
    const expansion = NO_EXPAND ? { ids: [], terms: "" } : await expansionOf(q.question);
    const p = await prepare(q.question, cachedAI, { ...v.opts, expansion });
    if (!p.done) {
      need += q.expected_ids.length;
      inPool += recall(q.expected_ids, [...p.retrieved.map((x) => x.id), ...p.ctxIds]);
      inCtx += recall(q.expected_ids, p.ctxIds);
      inTop5 += recall(q.expected_ids, p.ctxIds.slice(0, 5));
    }
    const r = {
      Q: q.id,
      pool: p.done ? 0 : new Set([...p.retrieved.map((x) => x.id), ...p.ctxIds]).size,
      ctx: p.done ? 0 : p.ctxIds.length,
      hit: q.expected_ids.length ? `${p.done ? 0 : recall(q.expected_ids, p.ctxIds)}/${q.expected_ids.length}` : "-",
      laws: p.base?.laws?.join("·") || "",
    };
    if (RETRIEVAL_ONLY) { rows.push(r); continue; }
    let a;
    if (p.done) a = p.done;
    else {
      const t = Date.now();
      try {
        const g = await gen(p.system, p.user, { maxTokens: 900, temperature: 0.2 });
        a = { ...finalize(p, g), genMs: Date.now() - t };
      } catch (e) {
        rows.push({ id: q.id, error: String(e.message || e).slice(0, 200), grounded: 0, noHalluc: 0, cited: 0, refusal: 0, score: 0, pass: false, comment: "생성 오류" });
        console.log(q.id, "생성 오류", e.message);
        continue;
      }
    }
    const row = { ...(await scoreRow(q, a, judge)), genMs: a.genMs || 0, ctxCount: r.ctx, ctxHit: r.hit };
    rows.push(row);
    console.log(`[${name}] ${q.id} ${row.score}/4 ${row.pass ? "합격" : "불합격"} · 근거 ${r.ctx}개 · 정답 근거 ${r.hit} — ${row.comment}`);
  }
  const retrieval = { need, expand: !NO_EXPAND, inPool: `${inPool}/${need}`, inContext: `${inCtx}/${need}`, inTop5: `${inTop5}/${need}` };
  if (RETRIEVAL_ONLY) {
    retrievalRows[name] = { label: v.label, ...retrieval, rows };
    console.log(name, v.label, retrieval);
    continue;
  }
  const summary = summarize(`${TAG}-${name}`, rows, testset, { label: v.label, opts: v.opts, gen: v.gen || "gemini", retrieval, avgGenMs: Math.round(rows.reduce((s, r) => s + (r.genMs || 0), 0) / rows.length), avgCtx: +(rows.reduce((s, r) => s + (r.ctxCount || 0), 0) / rows.filter((r) => r.ctxCount).length).toFixed(1) });
  writeFileSync(join(ROOT, "results", `exp-${TAG}-${name}.json`), JSON.stringify({ summary, rows }, null, 1));
  console.log(summary);
}
if (RETRIEVAL_ONLY) {
  writeFileSync(join(ROOT, "results", `retrieval-${TAG}${NO_EXPAND ? "-noexpand" : ""}.json`), JSON.stringify({ at: new Date().toISOString(), chunks: chunks.length, variants: retrievalRows }, null, 1));
  console.table(Object.entries(retrievalRows).map(([k, x]) => ({ 세팅: k, 설명: x.label, 후보안: x.inPool, 근거안: x.inContext, 근거5안: x.inTop5 })));
}
