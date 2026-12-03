// LLM-as-a-Judge: data/testset.json의 Q1~Q9를 /api/ask로 묻고 채점한다
// grounded · noHalluc = LLM 채점 / cited · refusal = 코드 채점 (기계적으로 정할 수 있는 항목은 코드로)
// 실행: node scripts/eval-judge.mjs [기준 URL] [실험 이름] [채점 제공자 gemini|workers]
//   예: node scripts/eval-judge.mjs https://law-note-ask.pages.dev exp6-deployed gemini
// 결과: results/judge-<실험 이름>.json
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { makeAI } from "../src/ai.mjs";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
if (existsSync(join(ROOT, ".dev.vars"))) process.loadEnvFile(join(ROOT, ".dev.vars"));
const BASE = process.argv[2] || "http://127.0.0.1:8788";
const NAME = process.argv[3] || "run";
const JUDGE_PROVIDER = process.argv[4] || "gemini";
const testset = JSON.parse(readFileSync(join(ROOT, "data", "testset.json"), "utf8"));
const chunkText = new Map(JSON.parse(readFileSync(join(ROOT, "data", "chunks.json"), "utf8")).map((c) => [c.id, c.text]));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// 채점 모델은 생성 모델과 다르게: 생성이 gemini-3.5-flash-lite면 채점은 flash-lite-latest 우선 / 생성이 Llama면 gpt-oss
const judgeAI = makeAI({
  provider: JUDGE_PROVIDER,
  geminiKey: process.env.GEMINI_API_KEY,
  genModels: JUDGE_PROVIDER === "gemini" ? ["gemini-flash-lite-latest", "gemini-3.1-flash-lite-preview", "gemini-flash-latest"] : ["@cf/openai/gpt-oss-120b"],
});

const RUBRIC = `너는 법령 Q&A 답변의 채점자다. [문항]의 정답 기준과 [답변]을 비교해 JSON만 출력한다.
- grounded: must_include의 각 항목이 답변에 의미상 들어 있으면 1, 하나라도 빠지거나 틀리면 0. 표현이 달라도 뜻이 같으면 들어 있는 것이다. should_refuse=true면 근거가 없다고 밝히고 숫자를 말하지 않았으면 1.
- noHalluc: 답변의 숫자·기간·금액·법적 효과가 모두 [인용 조문 원문]에 있으면 1, 원문에 없는 내용을 단정하면 0. 원문 내용을 쉬운 말로 바꾼 것은 할루시네이션이 아니다. [인용 조문 원문]을 끝까지 읽고 판단한다.
- comment: 감점 이유를 한국어 한 문장으로. 감점이 없으면 "감점 없음".
출력 형식: {"grounded":0|1,"noHalluc":0|1,"comment":"..."}`;

async function judge(prompt) {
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
}

async function askApi(question) {
  for (let attempt = 0; attempt < 3; attempt++) {
    const res = await fetch(`${BASE}/api/ask`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ question }) });
    const d = await res.json().catch(() => ({ ok: false, error: `응답 오류 ${res.status}` }));
    if (res.status === 429 && attempt < 2) { await sleep(30000); continue; }
    return d;
  }
}

const rows = [];
for (const q of testset) {
  const a = await askApi(q.question);
  if (!a?.ok) {
    rows.push({ id: q.id, error: a?.error, grounded: 0, noHalluc: 0, cited: 0, refusal: 0, score: 0, pass: false, comment: "API 오류: " + a?.error });
    console.log(q.id, "API 오류", a?.error);
    continue;
  }
  // 채점자에게는 잘리지 않은 조문 전문을 준다 (예전 600자 자른 원문 때문에 오판한 적이 있음)
  const citedText = a.citations.map((c) => chunkText.get(c.id) || "").join("\n\n");
  const prompt = `[문항]\n${JSON.stringify({ question: q.question, must_include: q.must_include, should_refuse: q.should_refuse, note: q.note })}\n\n[답변]\n${a.answer}\n\n[인용 조문 원문]\n${citedText || "(없음)"}`;
  let v;
  try {
    v = await judge(prompt);
    for (const k of ["grounded", "noHalluc"]) v[k] = Number(v[k]) === 1 ? 1 : 0;
  } catch (e) {
    v = { grounded: 0, noHalluc: 0, comment: "채점 실패: " + e.message };
  }
  const ids = a.citations.map((c) => c.id);
  v.cited = q.should_refuse ? (a.refused || ids.length === 0 ? 1 : 0) : q.expected_ids.some((id) => ids.includes(id)) ? 1 : 0;
  v.refusal = a.refused === q.should_refuse ? 1 : 0;
  const score = v.grounded + v.noHalluc + v.cited + v.refusal;
  const pass = score >= 3 && v.noHalluc === 1;
  rows.push({ id: q.id, ...v, score, pass, badges: a.badges, autoChecks: a.checks, genModel: a.model, provider: a.provider, expansion: a.expansion, context: a.context, citations: ids, answer: a.answer, ms: a.ms });
  console.log(`${q.id} ${score}/4 ${pass ? "합격" : "불합격"} — ${v.comment}`);
}

const passed = rows.filter((r) => r.pass).length;
const summary = {
  name: NAME,
  base: BASE,
  at: new Date().toISOString(),
  passed: `${passed}/${rows.length}`,
  hallucinations: rows.filter((r) => r.noHalluc === 0).length,
  q9Refused: rows.find((r) => r.id === "Q9")?.refusal === 1,
  outOfScopeRefused: `${rows.filter((r) => testset.find((q) => q.id === r.id)?.should_refuse && r.refusal === 1).length}/${testset.filter((q) => q.should_refuse).length}`,
  byType: Object.fromEntries(["답 있음", "경계", "거절"].map((k) => {
    const ids = testset.filter((q) => (k === "답 있음" ? +q.id.slice(1) <= 8 : q.type.startsWith(k))).map((q) => q.id);
    return [k, `${rows.filter((r) => ids.includes(r.id) && r.pass).length}/${ids.length}`];
  })),
  avgScore: +(rows.reduce((s, r) => s + r.score, 0) / rows.length).toFixed(2),
  avgMs: Math.round(rows.reduce((s, r) => s + (r.ms || 0), 0) / rows.length),
  goal: testset.length > 9 ? "합격 11/14 이상 · 할루시네이션 0 · 자료 밖 3문항 모두 거절" : "합격 7/9 이상 · 할루시네이션 0 · Q9 거절",
};
writeFileSync(join(ROOT, "results", `judge-${NAME}.json`), JSON.stringify({ summary, rows }, null, 1));
console.table(rows.map((r) => ({ Q: r.id, G: r.grounded, H: r.noHalluc, C: r.cited, R: r.refusal, score: r.score, pass: r.pass, badge: r.badges?.grounding })));
console.log(summary);
