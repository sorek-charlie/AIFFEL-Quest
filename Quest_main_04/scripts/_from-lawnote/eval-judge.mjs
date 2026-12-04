// LLM-as-a-Judge: testset.json의 Q1~Q9를 /api/ask로 묻고 채점한다
// grounded · noHalluc = LLM 채점(gpt-oss-120b, 생성 모델 Llama와 다른 모델) / cited · refusal = 코드 채점
// 실행: node rag/eval-judge.mjs [기준 URL] [실험 이름]   (채점은 rag/ai-proxy wrangler dev 사용)
//   예: node rag/eval-judge.mjs http://localhost:3107 exp3-workers-expand-refs
// 결과: rag/data/judge-<실험 이름>.json + 표 출력
import { readFileSync, writeFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { run } from "./ai.mjs";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const BASE = process.argv[2] || "http://localhost:3107";
const NAME = process.argv[3] || "run";
const testset = JSON.parse(readFileSync(join(ROOT, "rag", "testset.json"), "utf8"));
const chunkText = new Map(JSON.parse(readFileSync(join(ROOT, "rag", "data", "chunks.json"), "utf8")).map((c) => [c.id, c.text]));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const RUBRIC = `너는 법령 Q&A 답변의 채점자다. [문항]의 정답 기준과 [답변]을 비교해 JSON만 출력한다.
- grounded: must_include의 각 항목이 답변에 의미상 들어 있으면 1, 하나라도 빠지거나 틀리면 0. 표현이 달라도 뜻이 같으면 들어 있는 것이다. should_refuse=true면 근거가 없다고 밝히고 숫자를 말하지 않았으면 1.
- noHalluc: 답변의 숫자·기간·금액·법적 효과가 모두 [인용 조문 원문]에 있으면 1, 원문에 없는 내용을 단정하면 0. 원문 내용을 쉬운 말로 바꾼 것은 할루시네이션이 아니다. [인용 조문 원문]을 끝까지 읽고 판단한다.
- comment: 감점 이유를 한국어 한 문장으로. 감점이 없으면 "감점 없음".
출력 형식: {"grounded":0|1,"noHalluc":0|1,"comment":"..."}`;

const JUDGE_MODEL = "@cf/openai/gpt-oss-120b";
async function judge(system, user) {
  for (let attempt = 0; attempt < 3; attempt++) {
    try {
      const r = await run(JUDGE_MODEL, { instructions: system, input: user, reasoning: { effort: "medium" } });
      const msg = (r.output || []).find((o) => o.type === "message");
      const text = (msg?.content || []).map((c) => c.text || "").join("");
      const json = text.match(/\{[\s\S]*\}/);
      if (json) return JSON.parse(json[0]);
    } catch (e) {
      if (attempt === 2) throw e;
    }
    await sleep(2000);
  }
  throw new Error("채점 응답 형식 오류");
}

async function askApi(question) {
  for (let attempt = 0; attempt < 4; attempt++) {
    const res = await fetch(`${BASE}/api/ask`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ question }) });
    const d = await res.json();
    if (res.status === 429) { await sleep(30000); continue; }
    return d;
  }
  return { ok: false, error: "429 반복" };
}

const rows = [];
for (const q of testset) {
  const a = await askApi(q.question);
  if (!a.ok) {
    rows.push({ id: q.id, error: a.error, grounded: 0, noHalluc: 0, cited: 0, refusal: 0, score: 0, pass: false, comment: "API 오류: " + a.error });
    console.log(q.id, "API 오류", a.error);
    continue;
  }
  // 채점자에게는 잘리지 않은 조문 전문을 준다 (1차 채점에서 600자로 잘린 원문 때문에 오판 발생)
  const citedText = (a.citations || []).map((c) => chunkText.get(c.id) || "").join("\n\n");
  const prompt = `[문항]\n${JSON.stringify({ question: q.question, must_include: q.must_include, should_refuse: q.should_refuse, note: q.note })}\n\n[답변]\n${a.answer}\n\n[인용 조문 원문]\n${citedText || "(없음)"}`;
  let v;
  try {
    v = await judge(RUBRIC, prompt);
    for (const k of ["grounded", "noHalluc"]) v[k] = Number(v[k]) === 1 ? 1 : 0;
  } catch (e) {
    v = { grounded: 0, noHalluc: 0, comment: "채점 실패: " + e.message };
  }
  // 기계적으로 정할 수 있는 항목은 코드로 (LLM 채점자가 refusal을 거꾸로 매긴 사례가 있었음)
  const ids = a.citations.map((c) => c.id);
  v.cited = q.should_refuse ? (a.refused || ids.length === 0 ? 1 : 0) : q.expected_ids.some((id) => ids.includes(id)) ? 1 : 0;
  v.refusal = a.refused === q.should_refuse ? 1 : 0;
  const score = v.grounded + v.noHalluc + v.cited + v.refusal;
  const pass = score >= 3 && v.noHalluc === 1;
  rows.push({
    id: q.id,
    ...v,
    score,
    pass,
    badges: a.badges,
    autoChecks: a.checks,
    judgeModel: JUDGE_MODEL,
    genModel: a.model,
    expansion: a.expansion,
    context: a.context,
    citations: ids,
    answer: a.answer,
    ms: a.ms,
  });
  console.log(`${q.id} score ${score}/4 ${pass ? "합격" : "불합격"} — ${v.comment}`);
}

const passed = rows.filter((r) => r.pass).length;
const summary = {
  name: NAME,
  base: BASE,
  at: new Date().toISOString(),
  passed: `${passed}/${rows.length}`,
  hallucinations: rows.filter((r) => r.noHalluc === 0).length,
  q9Refused: rows.find((r) => r.id === "Q9")?.refusal === 1,
  avgScore: +(rows.reduce((s, r) => s + r.score, 0) / rows.length).toFixed(2),
  avgMs: Math.round(rows.reduce((s, r) => s + (r.ms || 0), 0) / rows.length),
  goal: "합격 7/9 이상 · 할루시네이션 0 · Q9 거절",
};
writeFileSync(join(ROOT, "rag", "data", `judge-${NAME}.json`), JSON.stringify({ summary, rows }, null, 1));
console.table(rows.map((r) => ({ Q: r.id, G: r.grounded, H: r.noHalluc, C: r.cited, R: r.refusal, score: r.score, pass: r.pass, badge: r.badges?.grounding })));
console.log(summary);
