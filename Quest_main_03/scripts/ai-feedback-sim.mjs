// AI 모의 사용자 피드백 — ※ 실제 사람 피드백이 아니다.
// 가상 이름의 판매자 페르소나 10명이 평가 세트에 없는 새 질문을 하고, AI(Claude)가 각 페르소나 입장에서 답을 읽고 만족도 1~5와 이유를 매긴다.
// 사람 피드백 수집 경로(/api/feedback → D1 → feedback-report)가 끝까지 동작하는지와, 자동 판정과의 일치율을 미리 보기 위한 리허설.
// 실행: 1) node scripts/ai-feedback-sim.mjs ask [기준 URL]     → results/ai-feedback-answers.json (답변 + 자동 판정)
//       2) data/ai-feedback-ratings.json 작성 (AI가 답을 읽고 페르소나별 rating · reason)
//       3) node scripts/ai-feedback-sim.mjs submit [기준 URL]  → /api/feedback 저장 (이유 앞에 "[AI 모의 · 이름]")
//       4) node scripts/feedback-report.mjs --local             → results/feedback-report.json
import { readFileSync, writeFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const mode = process.argv[2] || "ask";
const BASE = process.argv[3] || "http://127.0.0.1:8788";

// 이름은 모두 가상 인물이다 (실존 인물 아님).
export const PERSONAS = [
  { name: "한별", who: "스마트스토어 여성의류 1인 판매자", question: "손님이 옷을 입어 보고 택을 뗐는데 반품해 달래요. 거절할 수 있나요?" },
  { name: "도윤", who: "쿠팡 신선식품 판매자", question: "냉동 식품은 단순 변심 반품을 안 받는다고 상세페이지에 써도 되나요?" },
  { name: "서아", who: "자사몰 화장품 판매자", question: "상세페이지에 '피부과 전문의 추천'이라고 써도 되나요? 실제로 추천받은 적은 없어요." },
  { name: "지호", who: "수공예 소품 판매자", question: "주문 제작 상품은 환불이 안 된다고 약관에 넣으면 효력이 있나요?" },
  { name: "하린", who: "전자기기 판매자", question: "반품 상품을 받았는데 환불을 언제까지 해 줘야 하나요? 늦으면 뭐가 있나요?" },
  { name: "민준", who: "막 사업자등록을 한 초보 판매자", question: "종합소득세 신고는 언제 해야 하나요?" },
  { name: "유나", who: "해외 구매대행 판매자", question: "구매대행 상품도 7일 안에 반품을 받아야 하나요? 국제 배송비는 누가 내나요?" },
  { name: "태오", who: "건강식품 판매자", question: "체험단에게 무료로 제품을 주고 후기를 받았는데, 이걸 광고라고 밝혀야 하나요?" },
  { name: "소율", who: "가구 판매자", question: "배송이 2주 늦어졌는데 고객이 취소하겠대요. 위약금을 받을 수 있나요?" },
  { name: "이안", who: "디지털 콘텐츠(전자책) 판매자", question: "전자책을 다운로드한 뒤에도 청약철회를 해 줘야 하나요?" },
];

async function post(path, body) {
  const res = await fetch(`${BASE}${path}`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
  return res.json().catch(() => ({ ok: false, error: `응답 오류 ${res.status}` }));
}

if (mode === "ask") {
  const out = [];
  for (const p of PERSONAS) {
    const a = await post("/api/ask", { question: p.question });
    const j = a.ok ? await post("/api/judge", { question: p.question, answer: a.answer, context: a.context }) : null;
    out.push({ ...p, ok: a.ok, error: a.error, answer: a.answer, refused: a.refused, refusedBy: a.refusedBy, citations: (a.citations || []).map((c) => c.id), grounding: a.badges?.grounding, provider: a.provider, judge: j?.ok ? j : null, ms: a.ms });
    console.log(`${p.name}: ${a.ok ? `${a.badges?.grounding} · 판정 ${j?.score ?? "-"}` : a.error}`);
  }
  writeFileSync(join(ROOT, "results", "ai-feedback-answers.json"), JSON.stringify({ at: new Date().toISOString(), base: BASE, note: "AI 모의 사용자 — 실제 사람 피드백 아님", rows: out }, null, 1));
} else if (mode === "submit") {
  const answers = JSON.parse(readFileSync(join(ROOT, "results", "ai-feedback-answers.json"), "utf8")).rows;
  const ratings = JSON.parse(readFileSync(join(ROOT, "data", "ai-feedback-ratings.json"), "utf8"));
  for (const r of ratings) {
    const a = answers.find((x) => x.name === r.name);
    if (!a?.ok) continue;
    const judge = a.judge || null; // 판정 실패한 답은 판정 없음(일치율 계산에서 빠짐)
    const d = await post("/api/feedback", { vote: r.rating >= 3 ? "up" : "down", rating: r.rating, reason: `[AI 모의 · ${r.name}] ${r.reason}`, question: a.question, answer: a.answer, citations: a.citations.join(","), grounding: a.grounding, provider: a.provider, judge });
    console.log(r.name, r.rating, d.ok ? "저장" : d.error);
  }
}
