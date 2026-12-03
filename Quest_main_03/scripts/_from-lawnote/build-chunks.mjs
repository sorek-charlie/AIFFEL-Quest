// 법령 원문(legalize-kr) → 조 단위 청크 → rag/data/chunks.json
// 실행: node rag/build-chunks.mjs
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const KR = join(ROOT, "legalize-kr", "kr");

export const SOURCES = [
  { prefix: "전상법", short: "전자상거래법", file: "전자상거래등에서의소비자보호에관한법률/법률.md" },
  { prefix: "전상령", short: "전자상거래법 시행령", file: "전자상거래등에서의소비자보호에관한법률/시행령.md" },
  { prefix: "표광법", short: "표시광고법", file: "표시ㆍ광고의공정화에관한법률/법률.md" },
  { prefix: "표광령", short: "표시광고법 시행령", file: "표시ㆍ광고의공정화에관한법률/시행령.md" },
  { prefix: "약관법", short: "약관규제법", file: "약관의규제에관한법률/법률.md" },
];

function frontMatter(text) {
  const m = text.match(/^---\n([\s\S]*?)\n---/);
  const get = (k) => (m?.[1].match(new RegExp(`^${k}:\\s*'?(.*?)'?$`, "m")) || [])[1] || "";
  return { title: get("제목"), effective: get("시행일자"), url: get("출처") };
}

function clean(body) {
  return body
    .replace(/\*\*/g, "")
    .replace(/\\\./g, ".")
    .replace(/<개정[^>]*>|<신설[^>]*>|<전문개정[^>]*>/g, "")
    .replace(/[ \t]+\n/g, "\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

export function buildChunks() {
  const chunks = [];
  const skipped = [];
  for (const s of SOURCES) {
    const text = readFileSync(join(KR, s.file), "utf8").replace(/\r\n/g, "\n");
    const fm = frontMatter(text);
    for (const part of text.split(/^##### /m).slice(1)) {
      const m = part.match(/^제(\d+)조(?:의(\d+))?\s*(?:\(([^)]*)\))?/);
      if (!m) continue;
      const art = m[1] + (m[2] ? `의${m[2]}` : "");
      const id = `${s.prefix}-${art}`;
      const title = m[3] || "";
      // 다음 장·절 제목(## …) 앞에서 자른다
      const body = clean(part.slice(m[0].length).split(/^#{1,4} /m)[0]);
      if (!body || /^삭제/.test(body) || /^\(?삭제\)?\s*$/.test(body) || m[0].includes("삭제")) {
        skipped.push(id);
        continue;
      }
      const head = `[${id}] ${s.short} 제${m[1]}조${m[2] ? `의${m[2]}` : ""}(${title})`;
      chunks.push({
        id,
        law: fm.title,
        article: `제${m[1]}조${m[2] ? `의${m[2]}` : ""}`,
        title,
        effective: fm.effective,
        source_url: fm.url,
        text: `${head}\n${body}`,
      });
    }
  }
  return { chunks, skipped };
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) {
  const { chunks, skipped } = buildChunks();
  mkdirSync(join(ROOT, "rag", "data"), { recursive: true });
  writeFileSync(join(ROOT, "rag", "data", "chunks.json"), JSON.stringify(chunks, null, 1));
  const lens = chunks.map((c) => c.text.length).sort((a, b) => a - b);
  console.log(`chunks ${chunks.length}, skipped(삭제) ${skipped.length}: ${skipped.join(", ")}`);
  console.log(`length min ${lens[0]} / median ${lens[lens.length >> 1]} / max ${lens.at(-1)} / >1500자 ${lens.filter((l) => l > 1500).length}`);
}
