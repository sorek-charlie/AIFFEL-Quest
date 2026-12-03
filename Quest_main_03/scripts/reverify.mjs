// 저장된 평가 결과(results/judge-<실험>.json)의 답변을 다시 생성하지 않고, 현재 코드 검증(finalize)으로만 다시 검사한다.
// 검증 규칙을 바꿨을 때 같은 입력으로 전후를 비교하는 용도 (교안 08 "같은 입력 · 같은 집계 규칙").
// 실행: node scripts/reverify.mjs exp8b-prompt-id-section-url-weak
import { readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { finalize } from "../src/rag.mjs";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const name = process.argv[2];
const { rows } = JSON.parse(readFileSync(join(ROOT, "results", `judge-${name}.json`), "utf8"));
const out = rows.map((r) => {
  const p = { t0: Date.now(), base: { weak: r.badges?.grounding === "weak" }, ctxIds: r.context || [], sources: [], retrieved: [], expansion: r.expansion, topCos: 0 };
  const f = finalize(p, { text: r.answer || "", complete: true, model: r.genModel });
  return { Q: r.id, 이전배지: r.badges?.grounding, 지금배지: f.badges.grounding, 확인안된숫자: f.checks.ungroundedNumbers.join(" "), 모르는인용: f.checks.unknownCitations.join(" ") };
});
console.table(out);
console.log("바뀐 문항:", out.filter((o) => o.이전배지 !== o.지금배지).map((o) => o.Q).join(", ") || "없음");
