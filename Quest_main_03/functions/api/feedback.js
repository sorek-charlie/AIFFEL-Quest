// POST /api/feedback  {vote: up|down, rating: 1~5, reason, question, answer, citations, grounding, judge}
// 사람 평가(rating)와 같은 답변의 자동 판정(judge: score · grounded · noHalluc · cited · refusal · comment)을 한 행에 저장 → 나란히 읽기 (scripts/feedback-report.mjs) → D1 ask_feedback
import { json } from "../../src/limits.mjs";

export async function onRequestPost({ request, env }) {
  let b = {};
  try {
    b = await request.json();
  } catch {
    return json({ ok: false, error: "JSON 형식으로 보내 주세요." }, 400);
  }
  if (!["up", "down"].includes(b.vote)) return json({ ok: false, error: "vote는 up 또는 down입니다." }, 400);
  const s = (v, n) => String(v ?? "").slice(0, n);
  if (!env.DB) return json({ ok: true, stored: false });
  const rating = Number.isInteger(b.rating) && b.rating >= 1 && b.rating <= 5 ? b.rating : null;
  const j = b.judge && typeof b.judge === "object" ? b.judge : null;
  const judgeScore = j && Number.isFinite(+j.score) ? Math.max(0, Math.min(100, Math.round(+j.score))) : null;
  const judge = j ? JSON.stringify({ score: judgeScore, grounded: j.grounded, noHalluc: j.noHalluc, cited: j.cited, refusal: j.refusal, comment: s(j.comment, 200), model: s(j.judgeModel, 60) }) : "";
  await env.DB.prepare("INSERT INTO ask_feedback (at,vote,rating,reason,question,answer,citations,grounding,provider,judge_score,judge) VALUES (?,?,?,?,?,?,?,?,?,?,?)")
    .bind(Date.now(), b.vote, rating, s(b.reason, 500), s(b.question, 1000), s(b.answer, 4000), s(b.citations, 300), s(b.grounding, 20), s(b.provider, 20), judgeScore, judge)
    .run();
  return json({ ok: true, stored: true });
}
