// 화면용 LLM-as-a-Judge: 답변 하나를 근거 조문 전문과 함께 채점한다.
// grounded · noHalluc = LLM 판정 (생성과 다른 모델) / cited · refusal = 코드 판정 (기계적으로 정할 수 있는 항목)
// 정답 기준(must_include)이 없는 실제 사용자 질문용이라, 평가 스크립트(scripts/eval-judge.mjs)의 루브릭과 다르다.
import { idsIn, textOf, REFUSAL_MARK } from "./rag.mjs";

// 생성 1순위가 gemini-3.5-flash-lite라서 채점은 다른 모델부터 (자기 선호 편향 줄이기 — MT-Bench 논문 노트)
export const JUDGE_MODELS = {
  gemini: ["gemini-flash-lite-latest", "gemini-3.1-flash-lite-preview", "gemini-flash-latest"],
  workers: ["@cf/openai/gpt-oss-120b"],
};

export const JUDGE_RUBRIC = `너는 법령 안내 챗봇 답변의 채점자다. [질문] · [근거 조문 원문] · [답변]을 읽고 JSON 객체 하나만 출력한다.
- grounded: 답변의 내용이 [근거 조문 원문]에서 나왔으면 1, 원문과 관계없는 내용이 중심이면 0. 답변이 "근거 없음"으로 거절했고 원문에 실제로 답이 없으면 1.
- noHalluc: 답변의 숫자·기간·금액·법적 효과가 모두 원문에 있으면 1, 원문에 없는 것을 단정하면 0. 원문을 쉬운 말로 바꾼 것은 할루시네이션이 아니다. 원문을 끝까지 읽고 판단한다.
- score: 근거성과 정확성을 함께 본 0~100 정수.
- comment: 판단 이유를 한국어 한 문장으로. 감점이 없으면 "감점 없음".
출력 형식: {"grounded":0|1,"noHalluc":0|1,"score":0~100,"comment":"..."}`;

/**
 * @param {{question:string, answer:string, context:string[]}} input context = 생성에 쓴 근거 조문 ID
 * @param {{generate: Function}} judgeAI makeAI({genModels: JUDGE_MODELS[provider]})
 */
export async function judgeAnswer({ question, answer, context }, judgeAI) {
  const refusal = answer.trim().startsWith(REFUSAL_MARK);
  const ids = idsIn(answer);
  const cited = ids.length > 0;
  // 채점자에게는 인용 조문 + 생성 근거 전체를 잘리지 않은 원문으로 준다 (600자 자른 원문으로 오판한 적이 있음)
  const use = [...new Set([...ids, ...context])].slice(0, 12);
  const source = use.map(textOf).filter(Boolean).join("\n\n") || "(없음)";
  const prompt = `[질문]\n${question}\n\n[근거 조문 원문]\n${source}\n\n[답변]\n${answer}`;
  const { text, model } = await judgeAI.generate(JUDGE_RUBRIC, prompt, { maxTokens: 300, temperature: 0, json: true });
  const m = text.match(/\{[\s\S]*\}/);
  if (!m) throw new Error("판정 응답이 JSON이 아님");
  const v = JSON.parse(m[0]);
  const bit = (x) => (Number(x) === 1 ? 1 : 0);
  const score = Math.max(0, Math.min(100, Math.round(Number(v.score) || 0)));
  return {
    grounded: bit(v.grounded),
    noHalluc: bit(v.noHalluc),
    cited,
    refusal,
    score,
    comment: String(v.comment || "").slice(0, 200),
    judgeModel: model,
    input: { question, context: use, answerChars: answer.length },
  };
}
