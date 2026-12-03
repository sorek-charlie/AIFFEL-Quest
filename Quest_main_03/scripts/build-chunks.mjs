// data/laws/*.md (법제처 원문 사본) → 조 단위 청크 → data/chunks.json
// 실행: node scripts/build-chunks.mjs
import { readFileSync, writeFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
export const SOURCES = [
  { prefix: "전상법", short: "전자상거래법" },
  { prefix: "전상령", short: "전자상거래법 시행령" },
  { prefix: "표광법", short: "표시광고법" },
  { prefix: "표광령", short: "표시광고법 시행령" },
  { prefix: "약관법", short: "약관규제법" },
];
const fm = (text) => {
  const m = text.match(/^---\n([\s\S]*?)\n---/);
  const get = (k) => (m?.[1].match(new RegExp(`^${k}:\s*'?(.*?)'?$`, "m")) || [])[1] || "";
  return { title: get("제목"), effective: get("시행일자"), url: get("출처") };
};
const clean = (b) => b.replace(/\*\*/g, "").replace(/\\./g, ".").replace(/<개정[^>]*>|<신설[^>]*>|<전문개정[^>]*>/g, "").replace(/[ \t]+\n/g, "\n").replace(/\n{3,}/g, "\n\n").trim();

const chunks = [], skipped = [];
for (const s of SOURCES) {
  const text = readFileSync(join(ROOT, "data", "laws", `${s.prefix}.md`), "utf8").replace(/\r\n/g, "\n");
  const meta = fm(text);
  for (const part of text.split(/^##### /m).slice(1)) {
    // 가지조문은 "제21조의3" 형태 — 정규식을 "제(\d+의\d+)조"로 쓰면 54개가 빠진다
    const m = part.match(/^제(\d+)조(?:의(\d+))?\s*(?:\(([^)]*)\))?/);
    if (!m) continue;
    const art = m[1] + (m[2] ? `의${m[2]}` : "");
    const id = `${s.prefix}-${art}`;
    const body = clean(part.slice(m[0].length).split(/^#{1,4} /m)[0]);
    if (!body || /^삭제/.test(body) || m[0].includes("삭제")) { skipped.push(id); continue; }
    chunks.push({ id, law: meta.title, article: `제${art.replace("의", "조의").replace(/^(\d+)$/, "$1")}${m[2] ? "" : "조"}`.replace("조의", m[2] ? "조의" : ""), title: m[3] || "", effective: meta.effective, source_url: meta.url, text: `[${id}] ${s.short} 제${m[1]}조${m[2] ? `의${m[2]}` : ""}(${m[3] || ""})\n${body}` });
  }
}
for (const c of chunks) { const n = c.id.split("-")[1]; c.article = n.includes("의") ? `제${n.split("의")[0]}조의${n.split("의")[1]}` : `제${n}조`; }
writeFileSync(join(ROOT, "data", "chunks.json"), JSON.stringify(chunks, null, 1));
console.log(`청크 ${chunks.length}개 · 삭제 조문 제외 ${skipped.length}개: ${skipped.join(", ")}`);
