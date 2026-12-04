// 사람 피드백(만족도 1~5)과 같은 답변의 자동 판정(0~100)을 나란히 읽는다.
// 실행: node scripts/feedback-report.mjs [--local]   (wrangler 로그인 필요 · 기본은 배포 D1)
// 결과: 화면 표 + results/feedback-report.json
//   일치 기준: 사람 4~5점 ↔ 판정 80점 이상 / 사람 1~2점 ↔ 판정 80점 미만 (3점은 중립이라 제외)
import { execFileSync } from "node:child_process";
import { writeFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const where = process.argv.includes("--local") ? "--local" : "--remote";
const sql = "SELECT id, at, rating, vote, reason, question, grounding, judge_score, judge FROM ask_feedback ORDER BY id DESC LIMIT 200";
const out = execFileSync("npx", ["wrangler", "d1", "execute", "law-note-ask", where, "--json", "--command", JSON.stringify(sql)], { cwd: ROOT, encoding: "utf8", shell: true });
const rows = JSON.parse(out.slice(out.indexOf("[")))[0].results.map((r) => {
  const j = r.judge ? JSON.parse(r.judge) : {};
  return {
    id: r.id,
    at: new Date(r.at).toISOString().slice(0, 16).replace("T", " "),
    rating: r.rating,
    judge: r.judge_score,
    grounding: r.grounding,
    question: r.question.slice(0, 40),
    reason: r.reason,
    judgeComment: j.comment || "",
  };
});

const paired = rows.filter((r) => r.rating && r.rating !== 3 && r.judge !== null);
const agree = paired.filter((r) => (r.rating >= 4) === (r.judge >= 80));
const summary = {
  feedback: rows.length,
  withJudge: rows.filter((r) => r.judge !== null).length,
  avgRating: rows.length ? +(rows.reduce((s, r) => s + (r.rating || 0), 0) / rows.filter((r) => r.rating).length).toFixed(2) : null,
  agreement: paired.length ? `${agree.length}/${paired.length}` : "피드백 대기",
  disagreements: paired.filter((r) => !agree.includes(r)).map((r) => ({ id: r.id, rating: r.rating, judge: r.judge, question: r.question, reason: r.reason, judgeComment: r.judgeComment })),
};
writeFileSync(join(ROOT, "results", "feedback-report.json"), JSON.stringify({ at: new Date().toISOString(), summary, rows }, null, 1));
console.table(rows.map(({ id, at, rating, judge, grounding, question, reason }) => ({ id, at, 사람: rating, 판정: judge, 근거: grounding, 질문: question, 이유: reason })));
console.log(summary);
