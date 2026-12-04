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

// 강의(교안) 기준 "최소 120자 사실 단위 청크": 120자 미만 조문은 같은 법령의 다음 조문과 합친다 (마지막 조문이면 앞 조문과).
// 합친 청크의 id는 첫 조문 ID, ids에 들어 있는 조문 ID를 모두 둔다 → 답변이 어느 조문 ID로 인용해도 찾을 수 있다.
// 비교용으로 1조 = 1청크 버전은 data/chunks-article.json에 남긴다 (exp14 비교).
const MIN = +(process.argv.find((a) => a.startsWith("--min="))?.split("=")[1] ?? 120);
function merge(list) {
  const first = list[0];
  return {
    ...first,
    ids: list.map((c) => c.id),
    titles: list.map((c) => c.title),
    article: list.map((c) => c.article).join(" · "),
    title: list.map((c) => c.title).join(" · "),
    text: list.map((c) => c.text).join("\n\n"),
  };
}
function minChunks(all, min) {
  const out = [];
  for (const s of SOURCES) {
    const law = all.filter((c) => c.id.startsWith(s.prefix + "-"));
    const groups = [];
    let cur = [];
    for (const c of law) {
      cur.push(c);
      if (cur.reduce((n, x) => n + x.text.length, 0) >= min) { groups.push(cur); cur = []; }
    }
    if (cur.length) groups.length ? groups[groups.length - 1].push(...cur) : groups.push(cur);
    for (const g of groups) out.push(g.length === 1 ? g[0] : merge(g));
  }
  return out;
}
writeFileSync(join(ROOT, "data", "chunks-article.json"), JSON.stringify(chunks, null, 1));
const final = MIN > 0 ? minChunks(chunks, MIN) : chunks;
writeFileSync(join(ROOT, "data", "chunks.json"), JSON.stringify(final, null, 1));
const merged = final.filter((c) => c.ids);
console.log(`조문 ${chunks.length}개 · 삭제 조문 제외 ${skipped.length}개: ${skipped.join(", ")}`);
console.log(`청크 ${final.length}개 (최소 ${MIN}자) · 합친 청크 ${merged.length}개: ${merged.map((c) => c.ids.join("+")).join(", ")} · 가장 짧은 청크 ${Math.min(...final.map((c) => c.text.length))}자`);
