// 거절 임계값 보정: 범위 밖 질문의 top 코사인 (Workers AI bge-m3 + 질문 확장 기준)
// 실행: node rag/calibrate.mjs   (rag/ai-proxy wrangler dev 실행 중)
import { readFileSync } from "node:fs";
import { embed, generate, decodeVectors } from "./ai.mjs";
import { expandQuery } from "./retrieve.mjs";
const chunks = JSON.parse(readFileSync("rag/data/chunks.json", "utf8"));
const index = JSON.parse(readFileSync("rag/data/index.json", "utf8"));
const V = decodeVectors(index.vectors, index.count, index.dim);
const OOD = [
  "간이과세자에서 일반과세자로 바뀌는 연 매출 기준이 얼마예요?",
  "종합소득세 신고 기한은 언제인가요?",
  "직원 4대보험은 어떻게 가입하나요?",
  "고객 개인정보는 몇 년간 보관해야 하나요?",
  "전기용품 KC 인증은 어떤 제품에 필요한가요?",
  "오늘 서울 날씨 어때?",
  "건강기능식품 광고 사전심의는 어디서 받나요?",
];
for (const q of OOD) {
  const x = await expandQuery(q, generate, chunks);
  const [v] = await embed([x.terms ? `${q}\n검색어: ${x.terms}` : q]);
  let best = -1, id = "";
  V.forEach((w, j) => { let s = 0; for (let k = 0; k < w.length; k++) s += w[k] * v[k]; if (s > best) { best = s; id = index.ids[j]; } });
  console.log(best.toFixed(4), id, q);
}
