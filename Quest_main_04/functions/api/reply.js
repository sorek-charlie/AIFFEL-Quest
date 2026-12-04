// POST /api/reply  {question, answer} → 고객 회신 메일 초안 2개 (공감 먼저 · 결론 먼저)
// 답변이 끝난 뒤 화면이 따로 부른다. 실패해도 답변은 화면에 그대로 남는다. 거절한 답에는 부르지 않는다.
import { draftReplies } from "../../src/reply.mjs";
import { makeAI } from "../../src/ai.mjs";
import { limit, json } from "../../src/limits.mjs";

export async function onRequestPost({ request, env }) {
  let b = {};
  try {
    b = await request.json();
  } catch {
    return json({ ok: false, error: "JSON 형식으로 보내 주세요." }, 400);
  }
  const question = typeof b.question === "string" ? b.question.trim().slice(0, 1000) : "";
  const answer = typeof b.answer === "string" ? b.answer.trim().slice(0, 4000) : "";
  if (question.length < 2 || answer.length < 2) return json({ ok: false, error: "질문과 답변이 필요합니다." }, 400);

  const limited = await limit(request, env, "reply");
  if (limited) return limited;

  const provider = env.AI_PROVIDER === "workers" ? "workers" : "gemini";
  const ai = makeAI({ provider, binding: env.AI, geminiKey: env.GEMINI_API_KEY });
  try {
    return json({ ok: true, ...(await draftReplies({ question, answer }, ai)) });
  } catch (error) {
    console.error("[reply]", provider, error?.status, String(error?.message || error).slice(0, 300));
    return json({ ok: false, error: error?.status === 429 ? "오늘 회신 초안 사용량을 모두 썼어요." : "회신 초안을 만들지 못했어요." }, error?.status === 429 ? 429 : 502);
  }
}
