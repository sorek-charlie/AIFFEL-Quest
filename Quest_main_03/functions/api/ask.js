// POST /api/ask  {question, stream?} → RAG 답변 (로그인 없이 공개 · 횟수 제한)
//   stream: true  → text/event-stream: meta(근거 조문 · 검색 과정) → delta(답변 조각 …) → done(검증까지 끝난 결과) | error
//   stream 없음   → JSON 한 번에 (평가 스크립트용)
// 사용자가 중지하면 연결이 끊기고, 쓰기 실패를 감지해 생성 요청도 멈춘다.
import { ask, prepare, finalize } from "../../src/rag.mjs";
import { makeAI } from "../../src/ai.mjs";
import { limit, json } from "../../src/limits.mjs";

function failure(error) {
  if (error?.status === 429) return { status: 429, error: "오늘 준비된 AI 사용량을 모두 썼습니다. 잠시 후 또는 내일 다시 이용해 주세요." };
  if (error?.status === 504) return { status: 504, error: "답변이 늦어지고 있어요. 잠시 후 다시 시도해 주세요." };
  return { status: 502, error: "지금은 답변을 만들지 못했습니다. 잠시 후 다시 시도해 주세요." };
}

export async function onRequestPost({ request, env, waitUntil }) {
  let body = {};
  try {
    body = await request.json();
  } catch {
    return json({ ok: false, error: "JSON 형식으로 보내 주세요." }, 400);
  }
  const question = typeof body.question === "string" ? body.question.trim() : "";
  if (question.length < 2 || question.length > 1000) return json({ ok: false, error: "질문은 2~1000자로 입력해 주세요." }, 400);

  const limited = await limit(request, env);
  if (limited) return limited;

  const provider = env.AI_PROVIDER === "workers" ? "workers" : "gemini";
  const ai = makeAI({ provider, binding: env.AI, geminiKey: env.GEMINI_API_KEY });

  if (!body.stream) {
    try {
      return json(await ask(question, ai));
    } catch (error) {
      console.error("[ask]", provider, error?.status, String(error?.message || error).slice(0, 300));
      const f = failure(error);
      return json({ ok: false, error: f.error }, f.status);
    }
  }

  // ---------- 스트리밍 ----------
  const { readable, writable } = new TransformStream();
  const writer = writable.getWriter();
  const enc = new TextEncoder();
  const stop = new AbortController();
  const send = async (event, data) => {
    if (stop.signal.aborted) return;
    try {
      await writer.write(enc.encode(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`));
    } catch {
      stop.abort(); // 브라우저가 연결을 끊음 = 사용자가 중지
    }
  };

  const work = (async () => {
    try {
      const p = await prepare(question, ai);
      if (p.done) {
        await send("meta", { ...p.done, sources: [] });
        await send("done", p.done);
        return;
      }
      await send("meta", { ...p.base, sources: p.sources, retrieved: p.retrieved, context: p.ctxIds, expansion: p.expansion });
      const g = await ai.generateStream(p.system, p.user, { maxTokens: 900, temperature: 0.2, signal: stop.signal }, (t) => send("delta", { t }));
      await send("done", finalize(p, g));
    } catch (error) {
      console.error("[ask:stream]", provider, error?.status, String(error?.message || error).slice(0, 300));
      const f = failure(error);
      await send("error", { ok: false, status: f.status, error: f.error });
    } finally {
      try { await writer.close(); } catch {}
    }
  })();
  waitUntil(work);

  return new Response(readable, {
    headers: { "content-type": "text/event-stream; charset=utf-8", "cache-control": "no-store", "x-accel-buffering": "no" },
  });
}
