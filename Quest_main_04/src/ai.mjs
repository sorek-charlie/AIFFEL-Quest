// AI 제공자 공통 인터페이스: embed(texts, kind) · generate(system, user, opts)
// provider = "gemini"  : gemini-embedding-001(768) + gemini-3.5-flash-lite → (한도·과부하 시) 다음 모델
// provider = "workers" : Cloudflare Workers AI bge-m3(1024) + Llama 3.3 70B → gpt-oss-120b
// 배포(Pages Functions)에서는 env.AI 바인딩 · env.GEMINI_API_KEY를, 로컬 스크립트에서는 ai-proxy · .dev.vars를 쓴다.

export const PROVIDERS = {
  gemini: {
    embedModel: "gemini-embedding-001",
    embedDim: 768,
    // 무료 한도는 모델별 하루 요청 수라서 앞 모델이 429면 다음 모델로 넘어간다.
    // 2026-12-03: 3-flash-preview 하루 한도 소진 · flash-latest 과부하(503) → lite 계열을 앞에 둠
    genModels: ["gemini-3.5-flash-lite", "gemini-flash-lite-latest", "gemini-3.1-flash-lite-preview", "gemini-3-flash-preview"],
    // 원 질문 top 코사인이 이 값 미만이면 LLM을 부르지 않고 거절 (docs/03_검색결과.md 보정)
    gate: 0.6,
    index: "index-gemini.json",
  },
  workers: {
    embedModel: "@cf/baai/bge-m3",
    embedDim: 1024,
    genModels: ["@cf/meta/llama-3.3-70b-instruct-fp8-fast", "@cf/openai/gpt-oss-120b"],
    gate: 0.5,
    index: "index-workers.json",
  },
};

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
function normalize(v) {
  let s = 0;
  for (const x of v) s += x * x;
  const n = Math.sqrt(s) || 1;
  return v.map((x) => x / n);
}
function httpError(message, status) {
  const e = new Error(message);
  e.status = status;
  return e;
}

/**
 * @param {{provider?: "gemini"|"workers", binding?: any, geminiKey?: string, proxy?: string, genModels?: string[]}} opts
 */
export function makeAI({ provider = "gemini", binding, geminiKey, proxy = "http://127.0.0.1:8787/run", genModels } = {}) {
  const base = PROVIDERS[provider];
  if (!base) throw new Error(`알 수 없는 AI 제공자: ${provider}`);
  const cfg = { ...base, genModels: genModels || base.genModels };

  // ---------- Workers AI ----------
  async function run(model, input) {
    if (binding) {
      try {
        return await binding.run(model, input);
      } catch (e) {
        throw httpError(String(e?.message || e), /4006|neuron|limit/i.test(String(e?.message)) ? 429 : 502);
      }
    }
    const res = await fetch(proxy, { method: "POST", body: JSON.stringify({ model, input }) });
    const json = await res.json().catch(() => ({ ok: false, error: `프록시 응답 오류 ${res.status}` }));
    if (!json.ok) throw httpError(json.error || "Workers AI 실패", /4006|neuron|limit/i.test(json.error || "") ? 429 : 502);
    return json.result;
  }

  // ---------- Gemini ----------
  async function gemini(model, method, body, timeoutMs = 20000) {
    if (!geminiKey) throw httpError("GEMINI_API_KEY가 설정되지 않았습니다.", 503);
    for (let attempt = 0; attempt < 3; attempt++) {
      let res;
      try {
        res = await fetch(`https://generativelanguage.googleapis.com/v1beta/models/${model}:${method}`, {
          method: "POST",
          headers: { "content-type": "application/json", "x-goog-api-key": geminiKey },
          body: JSON.stringify(body),
          signal: AbortSignal.timeout(timeoutMs),
        });
      } catch {
        throw httpError(`시간 초과 ${model}`, 504);
      }
      if (res.status === 429 && method === "batchEmbedContents" && attempt < 2) {
        const text = await res.text();
        await sleep((+(text.match(/retry in ([\d.]+)s/i)?.[1] || 20) + 1) * 1000);
        continue;
      }
      if (!res.ok) throw httpError(`${model} ${res.status}: ${(await res.text()).slice(0, 200)}`, res.status);
      return res.json();
    }
    throw httpError("Gemini 한도 초과", 429);
  }

  async function embed(texts, kind = "query") {
    const out = [];
    if (provider === "workers") {
      for (let i = 0; i < texts.length; i += 20) {
        const r = await run(cfg.embedModel, { text: texts.slice(i, i + 20) });
        for (const v of r.data) out.push(normalize(v));
      }
      return out;
    }
    const taskType = kind === "document" ? "RETRIEVAL_DOCUMENT" : "RETRIEVAL_QUERY";
    for (let i = 0; i < texts.length; i += 20) {
      const j = await gemini(cfg.embedModel, "batchEmbedContents", {
        requests: texts.slice(i, i + 20).map((t) => ({
          model: `models/${cfg.embedModel}`,
          content: { parts: [{ text: t }] },
          taskType,
          outputDimensionality: cfg.embedDim,
        })),
      });
      for (const e of j.embeddings) out.push(normalize(e.values));
    }
    return out;
  }

  function geminiConfig(model, { maxTokens, temperature, json }) {
    // thinkingBudget:0은 flash 계열에서만 받는다 (flash-lite-latest는 400) → lite 계열은 생략
    const generationConfig = { temperature, maxOutputTokens: maxTokens };
    if (!model.includes("lite")) generationConfig.thinkingConfig = { thinkingBudget: 0 };
    if (json) generationConfig.responseMimeType = "application/json";
    return generationConfig;
  }

  /**
   * 스트리밍 생성: 조각이 올 때마다 onDelta(text). 첫 조각 전에 실패하면 다음 모델로 넘어간다.
   * signal이 끊기면(사용자 중지) 받은 데까지 돌려준다. Workers AI는 한 번에 받아 한 조각으로 보낸다.
   */
  async function generateStream(system, user, { maxTokens = 900, temperature = 0.2, signal } = {}, onDelta = () => {}) {
    if (provider !== "gemini") {
      const r = await generate(system, user, { maxTokens, temperature });
      onDelta(r.text);
      return r;
    }
    if (!geminiKey) throw httpError("GEMINI_API_KEY가 설정되지 않았습니다.", 503);
    let last = null;
    for (const model of cfg.genModels) {
      let text = "";
      let finish = null;
      try {
        const res = await fetch(`https://generativelanguage.googleapis.com/v1beta/models/${model}:streamGenerateContent?alt=sse`, {
          method: "POST",
          headers: { "content-type": "application/json", "x-goog-api-key": geminiKey },
          body: JSON.stringify({
            systemInstruction: { parts: [{ text: system }] },
            contents: [{ role: "user", parts: [{ text: user }] }],
            generationConfig: geminiConfig(model, { maxTokens, temperature }),
          }),
          signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(30000)]) : AbortSignal.timeout(30000),
        });
        if (!res.ok) throw httpError(`${model} ${res.status}: ${(await res.text()).slice(0, 200)}`, res.status);
        const reader = res.body.getReader();
        const dec = new TextDecoder();
        let buf = "";
        for (;;) {
          const { done, value } = await reader.read();
          if (done) break;
          buf += dec.decode(value, { stream: true });
          let nl;
          while ((nl = buf.indexOf("\n")) >= 0) {
            const line = buf.slice(0, nl).trim();
            buf = buf.slice(nl + 1);
            if (!line.startsWith("data:")) continue;
            const j = JSON.parse(line.slice(5));
            const cand = j.candidates?.[0];
            const piece = (cand?.content?.parts || []).map((p) => p.text || "").join("");
            if (piece) { text += piece; onDelta(piece); }
            if (cand?.finishReason) finish = cand.finishReason;
          }
        }
        if (!text.trim()) throw new Error("빈 응답");
        return { text: text.trim(), complete: finish === "STOP", model };
      } catch (e) {
        if (signal?.aborted) return { text: text.trim(), complete: false, model, aborted: true };
        if (text) return { text: text.trim(), complete: false, model }; // 중간에 끊김: 받은 만큼 돌려줌
        last = e.name === "TimeoutError" ? httpError(`시간 초과 ${model}`, 504) : e;
      }
    }
    throw last ?? new Error("생성 실패");
  }

  async function generate(system, user, { maxTokens = 900, temperature = 0.2, json = false } = {}) {
    let last = null;
    for (const model of cfg.genModels) {
      try {
        if (provider === "gemini") {
          const generationConfig = geminiConfig(model, { maxTokens, temperature, json });
          const j = await gemini(model, "generateContent", {
            systemInstruction: { parts: [{ text: system }] },
            contents: [{ role: "user", parts: [{ text: user }] }],
            generationConfig,
          });
          const cand = j.candidates?.[0];
          const text = (cand?.content?.parts || []).map((p) => p.text || "").join("").trim();
          if (!text) throw new Error("빈 응답");
          return { text, complete: cand?.finishReason === "STOP", model };
        }
        if (model.includes("gpt-oss")) {
          const r = await run(model, { instructions: system, input: user, reasoning: { effort: "low" } });
          const msg = (r.output || []).find((o) => o.type === "message");
          const text = (msg?.content || []).map((c) => c.text || "").join("").trim();
          if (!text) throw new Error("빈 응답");
          return { text, complete: true, model };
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
        // Workers AI 한도는 계정 전체라 다음 모델도 같은 결과 → 바로 멈춤. Gemini는 모델별 한도라 다음 모델로.
        if (e.status === 429 && provider === "workers") throw e;
      }
    }
    throw last ?? new Error("생성 실패");
  }

  return { provider, ...cfg, embed, generate, generateStream, run };
}

/**
 * 로컬 Ollama 생성 (엔진 비교 실험 전용 — 배포본은 쓰지 않음). 강의 권장 구조 "로컬 Ollama vs API 엔진" 비교용.
 * qwen3.5는 생각(thinking) 모델이라 think:false로 끈다. 실행: ollama serve (기본 127.0.0.1:11434)
 */
export function ollamaGenerate(model = "qwen3.5:4b", base = "http://127.0.0.1:11434") {
  return async function generate(system, user, { maxTokens = 900, temperature = 0.2 } = {}) {
    const res = await fetch(`${base}/api/chat`, {
      method: "POST",
      body: JSON.stringify({ model, stream: false, think: false, messages: [{ role: "system", content: system }, { role: "user", content: user }], options: { temperature, num_predict: maxTokens, num_ctx: 16384 } }),
      signal: AbortSignal.timeout(600000),
    });
    if (!res.ok) throw httpError(`ollama ${model} ${res.status}: ${(await res.text()).slice(0, 200)}`, res.status);
    const j = await res.json();
    const text = String(j.message?.content || "").replace(/<think>[\s\S]*?<\/think>/g, "").trim();
    if (!text) throw new Error("빈 응답");
    return { text, complete: j.done_reason === "stop", model: `ollama:${model}` };
  };
}

/**
 * OpenAI 호환 서버 생성 (엔진 비교 실험 전용) — 강의 권장 "Colab vLLM + ngrok".
 * base = ngrok 주소 (예: https://xxxx.ngrok-free.app), model = /v1/models의 id (비우면 첫 모델)
 */
export function openaiCompatGenerate(base, model = "") {
  const root = base.replace(/\/+$/, "").replace(/\/v1$/, "");
  const headers = { "content-type": "application/json", "ngrok-skip-browser-warning": "1" };
  let resolved = model;
  return async function generate(system, user, { maxTokens = 900, temperature = 0.2 } = {}) {
    if (!resolved) {
      const m = await fetch(`${root}/v1/models`, { headers }).then((r) => r.json());
      resolved = m.data?.[0]?.id;
      if (!resolved) throw new Error("vLLM 모델 목록이 비어 있음");
    }
    const res = await fetch(`${root}/v1/chat/completions`, {
      method: "POST",
      headers,
      body: JSON.stringify({ model: resolved, messages: [{ role: "system", content: system }, { role: "user", content: user }], max_tokens: maxTokens, temperature, chat_template_kwargs: { enable_thinking: false } }),
      signal: AbortSignal.timeout(300000),
    });
    if (!res.ok) throw httpError(`vllm ${resolved} ${res.status}: ${(await res.text()).slice(0, 200)}`, res.status);
    const j = await res.json();
    const c = j.choices?.[0];
    const text = String(c?.message?.content || "").replace(/<think>[\s\S]*?<\/think>/g, "").trim();
    if (!text) throw new Error("빈 응답");
    return { text, complete: c?.finish_reason === "stop", model: `vllm:${resolved}` };
  };
}

// 벡터 저장 형식: Float32 → base64 (Node · Workers 공통)
export function decodeVectors(b64, count, dim) {
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  const f = new Float32Array(bytes.buffer);
  return Array.from({ length: count }, (_, i) => f.subarray(i * dim, (i + 1) * dim));
}
export function encodeVectors(vectors, dim) {
  const f = new Float32Array(vectors.length * dim);
  vectors.forEach((v, i) => f.set(v, i * dim));
  return Buffer.from(f.buffer).toString("base64");
}
