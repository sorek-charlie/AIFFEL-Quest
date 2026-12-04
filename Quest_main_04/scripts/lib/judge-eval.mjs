// 평가 세트 채점 공통 (eval-judge.mjs · eval-experiments.mjs)
// grounded · noHalluc = LLM 채점 / cited · refusal = 코드 채점 (기계적으로 정할 수 있는 항목은 코드로)
import { makeAI } from "../../src/ai.mjs";
import { chunkIdOf, textOf } from "../../src/rag.mjs";

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

export const RUBRIC = `너는 법령 Q&A 답변의 채점자다. [문항]의 정답 기준과 [답변]을 비교해 JSON만 출력한다.
- grounded: must_include의 각 항목이 답변에 의미상 들어 있으면 1, 하나라도 빠지거나 틀리면 0. 표현이 달라도 뜻이 같으면 들어 있는 것이다. should_refuse=true면 근거가 없다고 밝히고 숫자를 말하지 않았으면 1.
- noHalluc: 답변의 숫자·기간·금액·법적 효과가 모두 [인용 조문 원문]에 있으면 1, 원문에 없는 내용을 단정하면 0. 원문 내용을 쉬운 말로 바꾼 것은 할루시네이션이 아니다. [인용 조문 원문]을 끝까지 읽고 판단한다.
- comment: 감점 이유를 한국어 한 문장으로. 감점이 없으면 "감점 없음".
출력 형식: {"grounded":0|1,"noHalluc":0|1,"comment":"..."}`;

// 채점 모델은 생성 모델과 다르게: 생성이 gemini-3.5-flash-lite면 채점은 flash-lite-latest 우선 / 생성이 Llama면 gpt-oss
export function makeJudge(provider = "gemini", geminiKey = process.env.GEMINI_API_KEY) {
  const judgeAI = makeAI({
    provider,
    geminiKey,
    genModels: provider === "gemini" ? ["gemini-flash-lite-latest", "gemini-3.1-flash-lite-preview", "gemini-flash-latest"] : ["@cf/openai/gpt-oss-120b"],
  });
  return async function judge(prompt) {
    for (let attempt = 0; attempt < 3; attempt++) {
      try {
        const { text, model } = await judgeAI.generate(RUBRIC, prompt, { maxTokens: 400, temperature: 0 });
        const json = text.match(/\{[\s\S]*\}/);
        if (json) return { ...JSON.parse(json[0]), judgeModel: model };
      } catch (e) {
        if (attempt === 2) throw e;
        await sleep(e.status === 429 ? 30000 : 3000);
      }
    }
    throw new Error("채점 응답 형식 오류");
  };
}

/** 문항 q와 답변 결과 a(/api/ask 또는 rag.ask 결과)를 채점해 한 행으로 */
export async function scoreRow(q, a, judge) {
  // 채점자에게는 잘리지 않은 조문 전문을 준다 (예전 600자 자른 원문 때문에 오판한 적이 있음)
  const citedText = a.citations.map((c) => textOf(c.id)).join("\n\n");
  const prompt = `[문항]\n${JSON.stringify({ question: q.question, must_include: q.must_include, should_refuse: q.should_refuse, note: q.note })}\n\n[답변]\n${a.answer}\n\n[인용 조문 원문]\n${citedText || "(없음)"}`;
  let v;
  try {
    v = await judge(prompt);
    for (const k of ["grounded", "noHalluc"]) v[k] = Number(v[k]) === 1 ? 1 : 0;
  } catch (e) {
    v = { grounded: 0, noHalluc: 0, comment: "채점 실패: " + e.message };
  }
  // 정답 조문 ID는 청크 ID로 맞춰 비교 (120자 청크에서는 짧은 조문이 이웃 조문 청크에 들어 있음)
  const ids = a.citations.map((c) => c.id);
  const expected = q.expected_ids.map(chunkIdOf);
  v.cited = q.should_refuse ? (a.refused || ids.length === 0 ? 1 : 0) : expected.some((id) => ids.includes(id)) ? 1 : 0;
  v.refusal = a.refused === q.should_refuse ? 1 : 0;
  const score = v.grounded + v.noHalluc + v.cited + v.refusal;
  const pass = score >= 3 && v.noHalluc === 1;
  return { id: q.id, ...v, score, pass, badges: a.badges, autoChecks: a.checks, genModel: a.model, provider: a.provider, expansion: a.expansion, context: a.context, citations: ids, answer: a.answer, ms: a.ms };
}

export function summarize(name, rows, testset, extra = {}) {
  const passed = rows.filter((r) => r.pass).length;
  return {
    name,
    ...extra,
    at: new Date().toISOString(),
    passed: `${passed}/${rows.length}`,
    hallucinations: rows.filter((r) => r.noHalluc === 0).length,
    outOfScopeRefused: `${rows.filter((r) => testset.find((q) => q.id === r.id)?.should_refuse && r.refusal === 1).length}/${testset.filter((q) => q.should_refuse).length}`,
    byType: Object.fromEntries(
      ["답 있음", "경계", "거절"].map((k) => {
        const ids = testset.filter((q) => (k === "답 있음" ? +q.id.slice(1) <= 8 : q.type.startsWith(k))).map((q) => q.id);
        return [k, `${rows.filter((r) => ids.includes(r.id) && r.pass).length}/${ids.length}`];
      }),
    ),
    avgScore: +(rows.reduce((s, r) => s + r.score, 0) / rows.length).toFixed(2),
    avgMs: Math.round(rows.reduce((s, r) => s + (r.ms || 0), 0) / rows.length),
  };
}
