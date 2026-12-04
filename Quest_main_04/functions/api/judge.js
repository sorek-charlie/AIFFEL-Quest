// POST /api/judge  {question, answer, context: [근거 조문 ID]} → 자동 판정(LLM-as-a-Judge)
// 답변이 끝난 뒤 화면이 따로 부른다. 판정이 실패해도 답변은 화면에 그대로 남는다.
import { judgeAnswer, JUDGE_MODELS } from "../../src/judge.mjs";
import { makeAI } from "../../src/ai.mjs";
import { limit, json } from "../../src/limits.mjs";

const ID = /^[가-힣]{3}-\d+(?:의\d+)?$/;

export async function onRequestPost({ request, env }) {
  let b = {};
  try {
    b = await request.json();
  } catch {
    return json({ ok: false, error: "JSON 형식으로 보내 주세요." }, 400);
  }
  const question = typeof b.question === "string" ? b.question.trim().slice(0, 1000) : "";
  const answer = typeof b.answer === "string" ? b.answer.trim().slice(0, 4000) : "";
  const context = Array.isArray(b.context) ? b.context.filter((x) => typeof x === "string" && ID.test(x)).slice(0, 12) : [];
  if (question.length < 2 || answer.length < 2) return json({ ok: false, error: "질문과 답변이 필요합니다." }, 400);

  const limited = await limit(request, env, "judge");
  if (limited) return limited;

  const provider = env.AI_PROVIDER === "workers" ? "workers" : "gemini";
  const judgeAI = makeAI({ provider, binding: env.AI, geminiKey: env.GEMINI_API_KEY, genModels: JUDGE_MODELS[provider] });
  try {
    return json({ ok: true, ...(await judgeAnswer({ question, answer, context }, judgeAI)) });
  } catch (error) {
    console.error("[judge]", provider, error?.status, String(error?.message || error).slice(0, 300));
    return json({ ok: false, error: error?.status === 429 ? "오늘 판정 사용량을 모두 썼어요." : "판정을 불러오지 못했어요." }, error?.status === 429 ? 429 : 502);
  }
}
