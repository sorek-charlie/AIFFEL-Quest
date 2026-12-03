// 검색: 코사인(임베딩) + BM25(문자 2-gram) 하이브리드
// search()의 weak 표시용 기본값. 실제 거절(범위 판정)은 원 질문 기준으로 src/rag.mjs가 하고,
// 그 임계값은 제공자별로 src/ai.mjs PROVIDERS.gate 에 있다 (가이드북 0.55는 embeddinggemma 기준)
export const WEAK_THRESHOLD = 0.5;

function tokens(s) {
  const t = s.replace(/[^가-힣a-zA-Z0-9]+/g, " ").trim();
  const out = [];
  for (const w of t.split(" ")) {
    if (!w) continue;
    if (w.length === 1) out.push(w);
    for (let i = 0; i < w.length - 1; i++) out.push(w.slice(i, i + 2));
  }
  return out;
}

export function buildBm25(chunks) {
  const docs = chunks.map((c) => {
    const tf = new Map();
    const ts = tokens(c.text);
    for (const t of ts) tf.set(t, (tf.get(t) || 0) + 1);
    return { tf, len: ts.length };
  });
  const df = new Map();
  for (const d of docs) for (const t of d.tf.keys()) df.set(t, (df.get(t) || 0) + 1);
  const avg = docs.reduce((a, d) => a + d.len, 0) / docs.length;
  const N = docs.length;
  return (query) => {
    const q = [...new Set(tokens(query))];
    return docs.map((d) => {
      let s = 0;
      for (const t of q) {
        const f = d.tf.get(t);
        if (!f) continue;
        const idf = Math.log(1 + (N - df.get(t) + 0.5) / (df.get(t) + 0.5));
        s += (idf * f * 2.2) / (f + 1.2 * (0.25 + 0.75 * (d.len / avg)));
      }
      return s;
    });
  };
}

function dot(a, b) {
  let s = 0;
  for (let i = 0; i < a.length; i++) s += a[i] * b[i];
  return s;
}

// 반환: [{id, cos, bm25, via}] — 코사인 top kCos + (겹치지 않는) BM25 top kBm
export function search({ chunks, vectors, bm25, refs }, qVec, query, { kCos = 10, kBm = 5, hybrid = true, extraIds = [], refTop = 3, refMax = 4 } = {}) {
  const cos = vectors.map((v) => dot(v, qVec));
  const bm = bm25(query);
  const byCos = cos.map((s, i) => i).sort((a, b) => cos[b] - cos[a]).slice(0, kCos);
  const picked = byCos.map((i) => ({ i, via: "cos" }));
  if (hybrid) {
    const seen = new Set(byCos);
    const byBm = bm.map((s, i) => i).filter((i) => bm[i] > 0).sort((a, b) => bm[b] - bm[a]).slice(0, kBm);
    for (const i of byBm) if (!seen.has(i)) picked.push({ i, via: "bm25" });
  }
  const seenIdx = new Set(picked.map((p) => p.i));
  const indexOf = (id) => chunks.findIndex((c) => c.id === id);
  for (const id of extraIds) {
    const i = indexOf(id);
    if (i >= 0 && !seenIdx.has(i)) { picked.push({ i, via: "llm" }); seenIdx.add(i); }
  }
  if (refs) {
        const heads = [...byCos.slice(0, refTop).map((i) => chunks[i].id), ...extraIds];
    // 상위 조문 순서대로, 그 조문을 인용하는 시행령 조문을 붙인다 (최대 refMax개)
    const cand = [...new Set(heads.flatMap((id) => refs.get(id) || []))].map(indexOf).filter((i) => i >= 0 && !seenIdx.has(i));
    for (const i of cand.slice(0, refMax)) { picked.push({ i, via: "ref" }); seenIdx.add(i); }
  }
  const results = picked.map(({ i, via }) => ({ id: chunks[i].id, cos: +cos[i].toFixed(4), bm25: +bm[i].toFixed(2), via }));
  const top = cos[byCos[0]];
  return { results, topCos: +top.toFixed(4), weak: top < WEAK_THRESHOLD };
}

// 질문 확장 (실험 1): 일상 표현 → 법률 용어 + 관련 조문 ID. 조문 제목 목록을 힌트로 준다.
export function titleList(chunks) {
  return chunks.filter((c) => /법-/.test(c.id)).map((c) => `${c.id} ${c.title}`).join("; ");
}
export function expandSystem(titles) {
  return `너는 한국 법령 검색 도우미다. 사용자의 질문에 답하는 데 필요한 조문을 아래 [조문 목록]에서 고르고, 검색어를 만든다.
출력 형식(두 줄만): 
조문: ID, ID, ID   (목록에 있는 ID만, 최대 4개)
검색어: 법률 용어 5~10개를 쉼표로
설명을 쓰지 않는다. 목록에 없는 ID를 만들지 않는다.
[조문 목록]
${titles}`;
}
export async function expandQuery(question, generate, chunks) {
  try {
    const { text } = await generate(expandSystem(titleList(chunks)), question, { maxTokens: 120, temperature: 0 });
    const ids = [...new Set((text.match(/[가-힣]{3}-\d+(?:의\d+)?/g) || []))].filter((id) => chunks.some((c) => c.id === id)).slice(0, 4);
    const terms = (text.match(/검색어:\s*(.*)/) || [])[1] || "";
    return { ids, terms: terms.slice(0, 200) };
  } catch {
    return { ids: [], terms: "" };
  }
}

// 참조 확장 (실험 2): 시행령 조문이 "법 제N조"를 인용하면 법률 조문 → 시행령 조문 연결
const PAIRS = { 전상령: "전상법", 표광령: "표광법" };
export function buildRefs(chunks) {
  const refs = new Map();
  for (const c of chunks) {
    const [prefix] = c.id.split("-");
    const law = PAIRS[prefix];
    if (!law) continue;
    for (const m of c.text.matchAll(/법\s*제(\d+)조(?:의(\d+))?/g)) {
      const target = `${law}-${m[1]}${m[2] ? "의" + m[2] : ""}`;
      if (!refs.has(target)) refs.set(target, []);
      if (!refs.get(target).includes(c.id)) refs.get(target).push(c.id);
    }
  }
  return refs;
}
