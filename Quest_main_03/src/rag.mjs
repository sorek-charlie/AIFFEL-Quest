// RAG 질의응답 파이프라인
// 1) 원 질문 임베딩으로 범위 판정(거절 게이트 · 근거 약함 구간) → 2) 질문 확장(법률 용어 + 조문 ID)
// 3) 하이브리드 검색(코사인 + BM25) + 참조 확장(법률 → 시행령) → 4) 생성(스트리밍 가능) → 5) 근거 검증 · 문장 구조화
// prepare() → generate/generateStream → finalize() 로 나눠, /api/ask가 중간에 근거 조문을 먼저 보내고 답을 흘려보낼 수 있게 했다.
import chunks from "../data/chunks.json" with { type: "json" };
import indexGemini from "../data/index-gemini.json" with { type: "json" };
import indexWorkers from "../data/index-workers.json" with { type: "json" };
import { decodeVectors } from "./ai.mjs";
import { buildBm25, buildRefs, search, expandQuery, aliasMap, memberIds, lawFilterFor, rerank as rerankLLM } from "./retrieve.mjs";

export const REFUSAL_MARK = "근거 없음";
export const DISCLAIMER = "※ 참고용 안내이며 법률 자문이 아닙니다.";
// 원 질문 top 코사인이 gate 이상 gate+WEAK_MARGIN 미만이면 "근거 약함": 답은 하되 짧게, 화면에 경고
// 0.05(0.65 미만)로 시작했으나 추천 질문 "환불이 늦어지면 어떻게 되나요?"(0.640, 범위 안)가 걸려 0.03으로 좁힘 — Q9 간이과세(0.628)는 여전히 이 구간
export const WEAK_MARGIN = 0.03;

export const SYSTEM = `당신은 한국 온라인 판매자를 돕는 법령 안내 도우미다. 질문하는 사람은 고객 분쟁이나 제재 걱정으로 불안할 수 있다. 차분하고 정중한 존댓말로, 겁주지 않고 사실만 안내한다. 아래 규칙을 반드시 지킨다.
1. [근거] 블록에 있는 조문만 사용한다. 근거에 없는 법령·조문·숫자·기간·금액은 절대 말하지 않는다.
2. 문장마다 근거 조문 ID를 대괄호로 붙인다. 예: 7일 이내에 철회할 수 있습니다 [전상법-17]. 근거 블록은 [ID | 법령 조문(제목)] 형식이며, 인용에는 | 앞의 ID만 쓴다.
3. 질문 전체가 근거로 답할 수 없을 때만 첫 줄을 정확히 "${REFUSAL_MARK}"으로 쓰고, 가진 자료(전자상거래법·표시광고법·약관규제법)에 관련 조문이 없다고 짧게 말한 뒤 확인할 곳(관련 법령명이나 기관)만 안내한다. 숫자는 추측하지 않는다. 질문이 여러 개이고 일부만 근거가 있으면 "${REFUSAL_MARK}"을 쓰지 않는다: 근거가 있는 부분을 먼저 인용과 함께 답하고, 마지막에 나머지는 가진 자료에 없다고 분명히 말한다.
4. 조문의 원칙과 "다만" 이하 예외를 구분해 읽는다. 결론은 예외까지 반영해 쓴다 (예: "~할 수 없다. 다만 ~한 경우는 제외" → 그 경우에는 할 수 있다). 예외를 설명하는 문장은 "다만"으로 시작한다. 질문에 흔한 오해가 섞여 있으면 조문에 따라 바로잡고, 단정하기 어려우면 조건을 나눠 설명한다.
5. 반드시 한국어로만 3~8문장 쓴다. 첫 문장은 질문에 대한 결론 한 문장이다. 마지막 줄에 "${DISCLAIMER}"를 붙인다.
6. 질문이 약관 조항의 효력을 물으면 약관규제법 조문을 우선 근거로 쓴다.`;

const WEAK_NOTE = "주의: 질문과 가장 가까운 조문의 유사도가 낮습니다. 근거가 분명한 부분만 짧게 답하고, 근거가 없는 부분은 가진 자료에 없다고 말합니다.";

// 조문 ID → 청크. 120자 미만 조문은 이웃 조문과 합친 청크(ids)에 들어 있어, 조문 ID로 인용해도 찾을 수 있게 한다.
const alias = aliasMap(chunks);
const byId = new Map(chunks.flatMap((c) => memberIds(c).map((id) => [id, c])));
/** 조문 ID → 그 조문이 들어 있는 청크의 ID */
export const chunkIdOf = (id) => alias.get(id) || id;
const cache = new Map();
function corpus(ai) {
  if (!cache.has(ai.provider)) {
    const idx = ai.provider === "workers" ? indexWorkers : indexGemini;
    if (idx.dim !== ai.embedDim) throw new Error(`인덱스 차원(${idx.dim})과 임베딩 모델(${ai.embedDim})이 다릅니다`);
    if (idx.count !== chunks.length) throw new Error(`${ai.index}(${idx.count}개)가 chunks.json(${chunks.length}개)과 맞지 않습니다 — node scripts/build-index.mjs ${ai.provider}`);
    cache.set(ai.provider, { chunks, vectors: decodeVectors(idx.vectors, idx.count, idx.dim), bm25: buildBm25(chunks), refs: buildRefs(chunks), model: idx.model });
  }
  return cache.get(ai.provider);
}

function topScore(vectors, q) {
  let best = -1;
  for (const v of vectors) {
    let s = 0;
    for (let i = 0; i < v.length; i++) s += v[i] * q[i];
    if (s > best) best = s;
  }
  return +best.toFixed(4);
}

// 인용 표기: [전상법-17] 또는 [전상법-32, 전상법-34]
const ID = /[가-힣]{3}-\d+(?:의\d+)?/g;
const BRACKET = /\[([^\]]*[가-힣]{3}-\d[^\]]*)\]/g;
export const idsIn = (s) => [...new Set([...s.matchAll(BRACKET)].flatMap((m) => m[1].match(ID) || []))];

/** 조문 → 화면용 출처 객체 (ID · 섹션 · URL · 본문) */
export function sourceOf(id) {
  const x = byId.get(id);
  if (!x) return null;
  return { id: x.id, ids: memberIds(x), law: x.law, article: x.article, title: x.title, source_url: x.source_url, excerpt: x.text.split("\n").slice(1).join("\n") };
}
/** 판정용: 조문 전문 */
export const textOf = (id) => byId.get(id)?.text || "";

/** 프롬프트용 근거 블록: [ID | 섹션] + 출처 URL + 본문 (ID · 섹션 · URL을 잃지 않고 전달) */
function block(e) {
  const section = `${e.law} ${e.article}${e.title ? `(${e.title})` : ""}`;
  return `[${e.id} | ${section}]\n출처: ${e.source_url}\n${e.text.split("\n").slice(1).join("\n")}`;
}

/** 답변을 결론 / 문장별 근거 / 예외 문장 / 안내 문구로 나눈다 (화면 표시용) */
export function structure(text, refused) {
  const lines = text.replace(/\r/g, "").split("\n");
  const disclaimer = lines.some((l) => l.includes("참고용 안내")) ? DISCLAIMER : "";
  let body = lines.filter((l) => !l.includes("참고용 안내")).join(" ").trim();
  if (refused) body = body.replace(new RegExp("^" + REFUSAL_MARK + "\\s*"), "");
  const sentences = body
    .split(/(?<=[.?!])\s+(?=[^\s\]])/)
    .map((s) => s.trim())
    .filter(Boolean);
  const items = sentences.map((s) => {
    const cites = idsIn(s);
    const clean = s.replace(BRACKET, "").replace(/\s+([.,])/g, "$1").replace(/\s{2,}/g, " ").trim();
    return { text: clean, cites, exception: /^(다만|단,|예외|그러나)/.test(clean) };
  });
  return { conclusion: items[0] || null, items: items.slice(1), disclaimer };
}

/**
 * 1~3단계: 범위 판정 · 확장 · 검색 · 근거 조립.
 * 범위 밖이면 { done: 최종 결과 }를, 아니면 생성에 필요한 { system, user, ... }를 돌려준다.
 */
export const DEFAULTS = { expand: true, refs: true, hybrid: true, cosine: true, maxContext: 10, rerank: false, metaFilter: false };
export async function prepare(question, ai, opts = {}) {
  const { expand, refs, hybrid, cosine, maxContext, rerank, metaFilter, weakMargin = WEAK_MARGIN, expansion: given } = { ...DEFAULTS, ...opts };
  const t0 = Date.now();
  const c = corpus(ai);

  // 1) 범위 판정: 원 질문으로 한다 (질문 확장은 범위 밖 질문의 점수도 끌어올린다 — docs/03)
  const [rawVec] = await ai.embed([question], "query");
  const rawTopCos = topScore(c.vectors, rawVec);
  const weak = rawTopCos >= ai.gate && rawTopCos < ai.gate + weakMargin;
  const base = { ok: true, question, rawTopCos, weak, provider: ai.provider, embedModel: ai.embedModel, gate: ai.gate, weakBelow: +(ai.gate + weakMargin).toFixed(2) };
  if (rawTopCos < ai.gate) {
    const answer = `${REFUSAL_MARK}\n이 질문은 제가 가진 자료(전자상거래법·표시광고법·약관규제법)의 범위 밖이라 답을 드리기 어렵습니다. 해당 분야의 법령이나 담당 기관에서 확인해 주세요.\n${DISCLAIMER}`;
    return {
      t0,
      done: {
        ...base,
        answer,
        structured: structure(answer, true),
        refused: true,
        refusedBy: "threshold",
        citations: [],
        sources: [],
        retrieved: [],
        context: [],
        expansion: { ids: [], terms: "" },
        topCos: rawTopCos,
        checks: { complete: true, citedInContext: true, numbersGrounded: true, unknownCitations: [], ungroundedNumbers: [] },
        badges: { fluency: "ok", grounding: "refused" },
        model: "(호출 안 함)",
        ms: Date.now() - t0,
      },
    };
  }

  // 2) 질문 확장 → 3) 검색
  const expansion = given || (expand ? await expandQuery(question, ai.generate, chunks) : { ids: [], terms: "" });
  const query = expansion.terms ? `${question}\n검색어: ${expansion.terms}` : question;
  const [qVec] = expansion.terms ? await ai.embed([query], "query") : [rawVec];
  const laws = metaFilter ? lawFilterFor(question) : null;
  // 재순위를 쓰면 후보를 넉넉히(코사인 20 + BM25 10) 모은 뒤 줄인다 — 강의: "20개쯤 뽑고 재순위로 추리기"
  const pool = rerank ? { kCos: 20, kBm: 10 } : { kCos: Math.max(10, maxContext), kBm: Math.max(5, Math.ceil(maxContext / 2)) };
  const r = search({ ...c, refs: refs ? c.refs : null }, qVec, query, { ...pool, hybrid, cosine, laws, extraIds: expansion.ids });
  const retrieved = r.results;

  // 생성 근거: AI가 지목한 조문 → 코사인 상위 5 → 그 조문들을 인용하는 시행령(참조) → BM25 상위 2 → (자리가 남으면) 나머지 코사인 · BM25, 최대 maxContext개
  const cosTop = retrieved.filter((x) => x.via === "cos").map((x) => x.id);
  const bmTop = retrieved.filter((x) => x.via === "bm25").map((x) => x.id);
  const heads = [...expansion.ids, ...cosTop.slice(0, 3)];
  const refIds = refs ? heads.flatMap((id) => c.refs.get(id) || []).slice(0, 4) : [];
  let ctxIds = [...new Set([...expansion.ids, ...cosTop.slice(0, 5), ...refIds, ...bmTop.slice(0, 2), ...cosTop.slice(5), ...bmTop.slice(2)])].slice(0, maxContext);
  let reranked = null;
  if (rerank) {
    const cand = [...new Set(retrieved.map((x) => x.id))].map((id) => byId.get(id)).filter(Boolean);
    reranked = await rerankLLM(question, cand, ai.generate, maxContext);
    if (reranked) ctxIds = reranked;
  }
  const evidence = ctxIds.map((id) => byId.get(id)).filter(Boolean);
  const user = `${weak ? WEAK_NOTE + "\n\n" : ""}[근거]\n${evidence.map(block).join("\n\n---\n\n")}\n\n[질문]\n${question}`;
  return { t0, base: { ...base, laws, reranked: !!reranked }, expansion, retrieved, ctxIds, topCos: r.topCos, system: SYSTEM, user, sources: ctxIds.map(sourceOf).filter(Boolean) };
}

/** 5단계: 생성된 글을 검증하고 화면용 결과로 만든다 */
export function finalize(p, { text, complete, model, aborted = false }) {
  // 부분 답변인데 "근거 없음"으로 시작한 경우(질문 일부만 자료 밖 — exp14 배포 Q12): 근거 안의 조문을 인용했으면 거절이 아니라 부분 답변으로 본다
  if (text.startsWith(REFUSAL_MARK) && idsIn(text).some((id) => p.ctxIds.includes(chunkIdOf(id))))
    text = text.slice(REFUSAL_MARK.length).replace(/^[\s.:·-]+/, "");
  const refused = text.startsWith(REFUSAL_MARK);
  const citedIds = idsIn(text);
  const unknownCitations = citedIds.filter((id) => !p.ctxIds.includes(chunkIdOf(id)));
  const cited = [...new Map(citedIds.map(sourceOf).filter(Boolean).map((s) => [s.id, s])).values()];
  const citedText = citedIds.map(textOf).join("\n");
  const body = text.replace(/\[[^\]]*\]/g, "").replace(/※.*$/m, "");
  const ungroundedNumbers = refused ? [] : [...new Set(body.match(/\d+(?:\.\d+)?/g) || [])].filter((n) => n !== "0" && !citedText.includes(n));
  // 비율을 배수로 바꿔 쓴 경우: 원문 "100분의 2를 곱한" → 답 "2를 곱한" / "2배" (숫자 "2"는 원문에 있어 위 검사를 통과함 — exp8b Q7 사람 확인)
  if (!refused)
    for (const x of new Set([...citedText.matchAll(/100분의\s*(\d+(?:\.\d+)?)/g)].map((m) => m[1])))
      if (new RegExp(`(?<!100분의\\s*)(?<![\\d.])${x}\\s*(?:를|을)\\s*곱|(?<![\\d.])${x}\\s*배`).test(body)) ungroundedNumbers.push(`${x}(원문은 100분의 ${x})`);
  const citedInContext = unknownCitations.length === 0 && (refused || cited.length > 0);
  const numbersGrounded = ungroundedNumbers.length === 0;
  return {
    ...p.base,
    answer: text,
    structured: structure(text, refused),
    refused,
    refusedBy: refused ? "model" : null,
    aborted,
    citations: cited,
    sources: p.sources,
    retrieved: p.retrieved,
    context: p.ctxIds,
    expansion: p.expansion,
    topCos: p.topCos,
    checks: { complete, citedInContext, numbersGrounded, unknownCitations, ungroundedNumbers },
    badges: {
      // 문장이 끝까지 생성됐는가(자연스러움)와 출처가 있는가(근거)는 다른 사실이라 따로 둔다
      fluency: complete && text.length > 20 ? "ok" : "warn",
      grounding: refused ? "refused" : citedInContext && numbersGrounded ? (p.base.weak ? "weak" : "ok") : "warn",
    },
    model,
    ms: Date.now() - p.t0,
  };
}

/** 한 번에 답 받기 (스크립트 · 비스트리밍 API용) */
export async function ask(question, ai, opts = {}) {
  const p = await prepare(question, ai, opts);
  if (p.done) return p.done;
  const g = await ai.generate(p.system, p.user, { maxTokens: 900, temperature: 0.2 });
  return finalize(p, g);
}
