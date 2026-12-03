// Cloudflare Workers AI 공통 함수 (임베딩 · 생성)
// - 배포(Worker): worker.mjs가 /api/ask 요청에서만 globalThis.__RAG_AI = env.AI 로 넘겨준다
// - 로컬: rag/ai-proxy 를 `npx wrangler dev`로 띄우고 그 주소로 보낸다 (인증은 wrangler가 처리)
export const EMBED_MODEL = "@cf/baai/bge-m3";
export const EMBED_DIM = 1024;
// 앞 모델이 실패하면 다음 모델로 (2026-12-03 확인: qwen3-30b는 단종, gemma-3-12b는 계정에서 사용 불가)
export const GEN_MODELS = ["@cf/meta/llama-3.3-70b-instruct-fp8-fast", "@cf/openai/gpt-oss-120b"];
const PROXY = (typeof process !== "undefined" && process.env?.RAG_AI_PROXY) || "http://127.0.0.1:8787/run";

export async function run(model, input) {
  const binding = globalThis.__RAG_AI;
  if (binding) return binding.run(model, input);
  const res = await fetch(PROXY, { method: "POST", body: JSON.stringify({ model, input }) });
  const json = await res.json().catch(() => ({ ok: false, error: `프록시 응답 오류 ${res.status}` }));
  if (!json.ok) {
    const e = new Error(json.error || "Workers AI 실패");
    e.status = /429|limit|neuron/i.test(json.error || "") ? 429 : 502;
    throw e;
  }
  return json.result;
}

function normalize(v) {
  let s = 0;
  for (const x of v) s += x * x;
  const n = Math.sqrt(s) || 1;
  return v.map((x) => x / n);
}

export async function embed(texts) {
  const out = [];
  for (let i = 0; i < texts.length; i += 20) {
    const r = await run(EMBED_MODEL, { text: texts.slice(i, i + 20) });
    for (const v of r.data) out.push(normalize(v));
  }
  return out;
}

function gptOssText(result) {
  for (const item of result.output || []) {
    if (item.type === "message") return (item.content || []).map((c) => c.text || "").join("");
  }
  return "";
}

export async function generate(system, user, { maxTokens = 900, temperature = 0.2 } = {}) {
  let last = null;
  for (const model of GEN_MODELS) {
    try {
      if (model.includes("gpt-oss")) {
        const r = await run(model, { instructions: system, input: user, reasoning: { effort: "low" } });
        const text = gptOssText(r).trim();
        if (!text) throw new Error("빈 응답");
        return { text, complete: r.status ? r.status === "completed" : true, model };
      }
      const r = await run(model, {
        messages: [{ role: "system", content: system }, { role: "user", content: user }],
        max_tokens: maxTokens,
        temperature,
      });
      const text = String(r.response ?? "").trim();
      if (!text) throw new Error("빈 응답");
      const used = r.usage?.completion_tokens;
      return { text, complete: !(used && used >= maxTokens), model };
    } catch (e) {
      last = e;
      if (e.status === 429) throw e;
    }
  }
  throw last ?? new Error("생성 실패");
}

// 벡터 저장 형식: Float32 base64 (dim은 index.json에 기록)
export function encodeVectors(vectors, dim = EMBED_DIM) {
  const f = new Float32Array(vectors.length * dim);
  vectors.forEach((v, i) => f.set(v, i * dim));
  return Buffer.from(f.buffer).toString("base64");
}

export function decodeVectors(b64, count, dim = EMBED_DIM) {
  const buf = Buffer.from(b64, "base64");
  const f = new Float32Array(buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength));
  return Array.from({ length: count }, (_, i) => f.subarray(i * dim, (i + 1) * dim));
}
