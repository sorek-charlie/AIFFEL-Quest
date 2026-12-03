// LLM-as-a-Judge: data/testset.json의 Q1~Q14를 /api/ask로 묻고 채점한다
// grounded · noHalluc = LLM 채점 / cited · refusal = 코드 채점 (기계적으로 정할 수 있는 항목은 코드로)
// 실행: node scripts/eval-judge.mjs [기준 URL] [실험 이름] [채점 제공자 gemini|workers]
//   예: node scripts/eval-judge.mjs https://law-note-ask.pages.dev exp6-deployed gemini
// 결과: results/judge-<실험 이름>.json
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { makeJudge, scoreRow, summarize } from "./lib/judge-eval.mjs";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
if (existsSync(join(ROOT, ".dev.vars"))) process.loadEnvFile(join(ROOT, ".dev.vars"));
const BASE = process.argv[2] || "http://127.0.0.1:8788";
const NAME = process.argv[3] || "run";
const JUDGE_PROVIDER = process.argv[4] || "gemini";
const testset = JSON.parse(readFileSync(join(ROOT, "data", "testset.json"), "utf8"));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const judge = makeJudge(JUDGE_PROVIDER);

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
  const row = await scoreRow(q, a, judge);
  rows.push(row);
  console.log(`${q.id} ${row.score}/4 ${row.pass ? "합격" : "불합격"} — ${row.comment}`);
}

const summary = { ...summarize(NAME, rows, testset, { base: BASE }), goal: "합격 11/14 이상 · 할루시네이션 0 · 자료 밖 3문항 모두 거절" };
writeFileSync(join(ROOT, "results", `judge-${NAME}.json`), JSON.stringify({ summary, rows }, null, 1));
console.table(rows.map((r) => ({ Q: r.id, G: r.grounded, H: r.noHalluc, C: r.cited, R: r.refusal, score: r.score, pass: r.pass, badge: r.badges?.grounding })));
console.log(summary);
