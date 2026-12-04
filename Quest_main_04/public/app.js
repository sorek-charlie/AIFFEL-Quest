// 전자상거래 Claim 법령길잡이 — 한 질문 = 한 화면.
// 왼쪽: 주제(세팅 버튼) · 질문 · 만족도 / 오른쪽: 결론 · 답변 · 예외 · 관련 법 조문.
// 모델 출력은 모두 textContent로만 넣는다(HTML 주입 없음).

// 주제 고르기 = 전자상거래 소비자 클레임 TOP 10 (고객의 목소리). 판매자가 고객에게 받는 말 그대로 묻고, 답변 + 고객 회신 초안을 받는다.
// 2026-12-04 후보 12개를 로컬에서 3번씩 돌려 10개 모두 3/3 정상 답변(거절 0 · 출처 근거 정상 · 핵심 조문 인용 · 판정 100)인 것만 남김
//   예비(같은 기준 통과, 버튼에서 뺌): 판매자 연락처 표시(전상법-13) · 카드 결제 취소(전상법-18)
const TOPICS = [
  { label: "마음이 바뀌었는데 반품 안 된대요", q: "받은 지 3일밖에 안 됐는데 마음이 바뀌어서 반품하고 싶어요. 판매자가 단순 변심은 안 된다고 하는데, 정말 반품이 안 되나요?" },
  { label: "포장 뜯었다고 반품을 거절해요", q: "상품 확인하려고 포장 비닐만 뜯었는데, 포장을 뜯었으니 반품이 안 된대요. 이게 맞나요?" },
  { label: "광고랑 받은 상품이 달라요", q: "광고 사진이랑 실제로 받은 상품 색상과 재질이 완전히 달라요. 받은 지 3주가 지났는데 지금도 반품할 수 있나요?" },
  { label: "결제했는데 배송이 안 와요", q: "결제한 지 2주가 지났는데 아직 상품이 발송도 안 됐어요. 판매자는 언제까지 보내야 하고, 못 보내면 환불은 어떻게 되나요?" },
  { label: "반품했는데 환불이 안 들어와요", q: "반품한 상품이 판매자에게 도착한 지 일주일이 넘었는데 아직 환불이 안 됐어요. 환불은 언제까지 해 줘야 하나요?" },
  { label: "불량인데 반품비를 내래요", q: "받은 제품이 불량인데 판매자가 반품 배송비를 저보고 내라고 해요. 제가 내야 하나요?" },
  { label: "반품하니 위약금을 내래요", q: "반품하겠다고 했더니 판매자가 위약금을 내야 한다고 해요. 위약금을 내야 하나요?" },
  { label: "'반품 불가'라고 써 있대요", q: "상세페이지에 '어떠한 경우에도 반품 불가'라고 써 있다면서 반품을 거절해요. 이런 문구가 효력이 있나요?" },
  { label: "배송 중 파손, 책임 없대요", q: "배송 중에 상품이 파손됐는데, 약관에 '배송 중 파손은 책임지지 않음'이라고 되어 있다며 보상을 거절해요. 이 약관이 유효한가요?" },
  { label: "'판매 1위' 광고가 거짓 같아요", q: "'업계 판매량 1위'라는 광고를 보고 샀는데 근거가 없는 것 같아요. 이런 광고는 문제가 되지 않나요?" },
];
const VIA = { cos: "의미 검색", bm25: "키워드", llm: "AI가 지목", ref: "인용 관계" };
const FACES = [
  { e: "😣", t: "매우 아쉬워요" },
  { e: "🙁", t: "아쉬워요" },
  { e: "😐", t: "보통이에요" },
  { e: "🙂", t: "도움이 됐어요" },
  { e: "😄", t: "아주 도움이 됐어요" },
];
const ICON = {
  check: '<path d="M20 6 9 17l-5-5"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
  alert: '<path d="M12 9v4M12 17h.01"/><path d="M10.3 3.9 2.4 17.5A2 2 0 0 0 4.1 20.5h15.8a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z"/>',
  book: '<path d="M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2V5Z"/><path d="M4 19a2 2 0 0 1 2-2h13"/>',
  list: '<path d="M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01"/>',
};

const $ = (s, el = document) => el.querySelector(s);
const main = $("#main"), result = $("#result"), form = $("#composer"), input = $("#q"), send = $("#send");
const narrow = matchMedia("(max-width: 760px)");
const reduce = matchMedia("(prefers-reduced-motion: reduce)");
let busy = false;

function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (v !== undefined && v !== null && v !== false) el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) if (c !== null && c !== undefined && c !== false) el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  return el;
}
function icon(name) {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  s.setAttribute("viewBox", "0 0 24 24");
  s.setAttribute("class", "i");
  s.setAttribute("aria-hidden", "true");
  s.innerHTML = ICON[name]; // 고정 문자열만 사용
  return s;
}

// ---------- 오른쪽 처음 화면 ----------
// ---------- 화면 전환 (핸드폰: 메인 → 질문하기 → 답변, 각각 한 화면) ----------
function setView(v, push = true) {
  document.body.dataset.view = v;
  if (push && (location.hash || "#home") !== `#${v}`) history.pushState({ v }, "", v === "home" ? location.pathname : `#${v}`);
  window.scrollTo(0, 0);
}
addEventListener("popstate", () => {
  const v = location.hash.slice(1);
  setView(v === "ask" || (v === "answer" && result.childElementCount) ? v : "home", false);
});
function goAsk() { setView("ask"); if (!narrow.matches) input.focus(); }
const backBtn = () => h("button", { type: "button", class: "back only-mobile", onclick: goAsk }, "← 다른 질문하기");

// 핸드폰에서는 만족도를 답변 바로 아래로, 넓은 화면에서는 왼쪽으로
function placeRate() {
  const rate = $("#rate");
  const anchor = result.querySelector(".disclaimer");
  if (narrow.matches && anchor) result.insertBefore(rate, anchor);
  else if (rate.parentElement !== $(".side")) $(".side").insertBefore(rate, $("#trace"));
}
narrow.addEventListener("change", placeRate);

function welcome() {
  $("#welcome").replaceChildren(h("div", { class: "welcome" },
    h("h1", {}, "고객 일로 마음이 급하셨죠.", h("br"), "법 조문으로 차분히 확인해 드릴게요."),
    h("p", { class: "lead" }, "주제를 고르거나 상황을 적어 주시면, 답이 한 화면에 모두 정리돼요."),
    h("ul", { class: "facts" },
      h("li", {}, h("b", {}, "결론 먼저"), "맨 위 한 줄에 답을 드려요"),
      h("li", {}, h("b", {}, "예외도 따로"), "\"다만\" 조건을 노란 칸에 모아요"),
      h("li", {}, h("b", {}, "관련 법 원문"), "조문 번호를 누르면 원문이 보여요")),
    h("button", { type: "button", class: "cta only-mobile", onclick: goAsk }, "질문하기")));
}
welcome();

// ---------- 1. 주제 (세팅 버튼) ----------
const topicBtns = [];
function pickTopic(btn, render) {
  const on = btn.getAttribute("aria-pressed") !== "true";
  topicBtns.forEach((b) => b.setAttribute("aria-pressed", String(b === btn && on)));
  $("#suggest").replaceChildren(...(on ? render() : []));
}
// 버튼을 누르면 고객 클레임 문장이 질문 칸에 들어가고 바로 답변 + 고객 회신 초안을 받는다
TOPICS.forEach((t, i) => {
  const b = h("button", { type: "button", class: "topic claim", "aria-pressed": "false", title: t.q }, h("span", { class: "rank" }, String(i + 1)), t.label);
  b.addEventListener("click", () => {
    if (busy) return;
    b.setAttribute("aria-pressed", "false"); // 같은 버튼을 다시 눌러도 꺼지지 않고 다시 묻게
    pickTopic(b, () => [h("p", {}, "고객 클레임 TOP 10 · 고객이 보낸 말"), h("p", { class: "claim-q" }, `“${t.q}”`)]);
    input.value = t.q; onInput(); submit(t.q);
  });
  topicBtns.push(b);
});
const scopeBtn = h("button", { type: "button", class: "topic ghost", "aria-pressed": "false" }, "어떤 질문까지 되나요?");
scopeBtn.addEventListener("click", () => pickTopic(scopeBtn, () => [
  h("p", {}, "전자상거래법 · 표시광고법(각 시행령 포함) · 약관규제법 조문 203개 안에서만 답해요."),
  h("p", {}, "세금, 개인정보, 제품 인증, 판례처럼 자료 밖의 질문은 추측하지 않고 확인할 곳을 알려 드려요."),
]));
topicBtns.push(scopeBtn);
$("#topics").append(...topicBtns);

// ---------- 2. 질문 ----------
function onInput() { $("#count").textContent = `${input.value.length} / 1000`; }
input.addEventListener("input", onInput);
input.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); }
});
form.addEventListener("submit", (e) => { e.preventDefault(); submit(input.value); });

// ---------- 기다리는 동안: 점 3개 + 진행 타임라인 (질문 이해 · 조문 찾기 → 근거가 오면 답변 쓰기로 넘어감) ----------
function waiting(q) {
  const steps = ["질문 이해", "조문 찾기", "답변 쓰기", "근거 확인"].map((s) => h("li", {}, s));
  result.replaceChildren(backBtn(), h("div", { class: "waiting", role: "status" },
    h("p", { class: "q" }, `“${q}”`),
    h("p", {}, h("span", { class: "dots", "aria-hidden": "true" }, h("i"), h("i"), h("i")), " 조문을 차분히 살펴보고 있어요"),
    h("ol", { class: "timeline" }, steps)));
  let i = 0;
  const mark = () => steps.forEach((li, n) => (li.className = n < i ? "done" : n === i ? "on" : ""));
  mark();
  const timer = setInterval(() => { if (i < 1) { i++; mark(); } }, 1200);
  return () => clearInterval(timer);
}

// ---------- 공통 조각 ----------
function flashArticle(id) {
  // 120자 미만 조문은 이웃 조문과 한 청크라서 data-ids(공백 구분)로 찾는다
  const art = result.querySelector(`.article[data-ids~="${CSS.escape(id)}"]`);
  if (!art) return;
  art.scrollIntoView({ block: "nearest", behavior: reduce.matches ? "auto" : "smooth" });
  art.classList.add("flash");
  setTimeout(() => art.classList.remove("flash"), 1600);
}
const cite = (id) => h("button", { type: "button", class: "cite", "aria-label": `관련 법 ${id} 원문으로 이동`, onclick: () => flashArticle(id) }, id);

function lawsCard(list, { title = "관련 법", note = "" } = {}) {
  const card = h("section", { class: "card col", "aria-label": "관련 법 조문" },
    h("h3", {}, icon("book"), title, h("span", { class: "badge" }, `${list.length}개 조문`)));
  if (note) card.append(h("p", { class: "meta", style: "margin:-4px 0 10px" }, note));
  if (list.length)
    card.append(...list.map((c) => h("div", { class: "article", "data-id": c.id, "data-ids": (c.ids || [c.id]).join(" ") },
      h("h4", {}, h("span", { class: "id" }, c.id), `${c.law} ${c.article}${c.title ? `(${c.title})` : ""}`),
      h("pre", {}, c.excerpt),
      h("a", { href: c.source_url, target: "_blank", rel: "noopener noreferrer" }, "국가법령정보센터에서 보기 ↗"))));
  else card.append(h("p", { class: "none" }, "이 답에 인용된 조문이 없어요."));
  return card;
}

function helpCard() {
  return h("div", { class: "help" },
    h("strong", {}, "더 도움이 필요하시면"),
    h("ul", {},
      h("li", {}, h("a", { href: "https://www.law.go.kr", target: "_blank", rel: "noopener noreferrer" }, "국가법령정보센터"), " — 법령 원문 · 시행규칙 · 고시 확인"),
      h("li", {}, "1372 소비자상담센터 — 고객과의 분쟁 조정 문의"),
      h("li", {}, "대한법률구조공단 132 — 법률 상담")),
    h("p", { class: "meta" }, "운영 시간은 각 기관 안내를 확인해 주세요."));
}

const weakNote = (m) => h("div", { class: "status warn" }, icon("alert"),
  `근거 약함 · 질문과 가장 가까운 조문의 유사도가 ${m.rawTopCos}로 낮아요(기준 ${m.weakBelow} 미만). 근거가 분명한 부분만 짧게 답하도록 했어요.`);

// ---------- 스트리밍 중 화면: 답이 흘러 들어오는 동안 근거 조문은 이미 오른쪽에 ----------
function renderLive(meta, q) {
  const live = h("p", { class: "conclusion live" });
  const head = h("section", { class: "card head-card" },
    h("p", { class: "asked" }, `질문 · ${q}`),
    h("span", { class: "label" }, "답변 쓰는 중"),
    live,
    h("p", { class: "progress" }, h("span", { class: "dots", "aria-hidden": "true" }, h("i"), h("i"), h("i")), ` 조문 ${meta.context.length}개를 근거로 답을 쓰고 있어요 · 중지하면 받은 데까지 남겨 둬요`));
  if (meta.weak) head.append(weakNote(meta));
  const left = h("section", { class: "card col", "aria-label": "답변과 예외" },
    h("div", { class: "sub" }, h("h3", {}, icon("list"), "답변"), h("p", { class: "none" }, "답이 끝나면 결론 · 답변 · 예외로 나눠 정리해 드려요.")));
  result.replaceChildren(backBtn(), head,
    h("div", { class: "grid" }, left, lawsCard(meta.sources, { title: "찾은 조문", note: "답에 실제로 인용된 조문만 끝난 뒤 남겨요." })),
    h("p", { class: "disclaimer" }, "※ 참고용 안내이며 법률 자문이 아닙니다."));
  return (t) => { live.textContent += t; };
}

// 중지했을 때: 받은 부분 + 찾은 조문 유지
function renderStopped(text, meta, q) {
  const head = h("section", { class: "card head-card" },
    h("p", { class: "asked" }, `질문 · ${q}`),
    h("span", { class: "label" }, "중지한 답변"),
    h("p", { class: "conclusion" }, text || "(받은 내용이 없어요)"),
    h("div", { class: "status warn" }, icon("info"), "답변을 중지했어요. 받은 데까지만 보여 드려요 — 끝까지 확인되지 않은 답이라 근거 검증과 자동 판정은 하지 않았어요."));
  result.replaceChildren(backBtn(), head,
    h("div", { class: "grid" }, h("section", { class: "card col" }, h("h3", {}, icon("info"), "이어서 확인하려면"), h("p", { class: "none" }, "같은 질문을 다시 보내면 처음부터 다시 답해요.")),
      lawsCard(meta?.sources || [], { title: "찾은 조문" })),
    h("p", { class: "disclaimer" }, "※ 참고용 안내이며 법률 자문이 아닙니다."));
}

// ---------- 확인 3가지: 문장 완성 · 출처 근거 · AI 판정 (서로 다른 사실이라 따로 보여 줌) ----------
function checkStrip(r) {
  const fl = r.badges.fluency === "ok";
  const g = r.badges.grounding;
  const pill = (state, name, value) => h("div", { class: `pill ${state}` }, h("span", { class: "k" }, name), h("span", { class: "v" }, value));
  const groundText = {
    ok: `조문 ${r.citations.length}개 인용 · 숫자 원문 일치`,
    weak: `조문 ${r.citations.length}개 인용 · 근거 약함`,
    refused: "자료 밖 · 추측 안 함",
    warn: "확인 필요",
  }[g];
  const judge = pill("pending", "AI 판정", "판정 중…");
  const strip = h("div", { class: "checks", role: "group", "aria-label": "답변 확인 결과" },
    pill(fl ? "ok" : "warn", "문장 완성", fl ? "끝까지 자연스럽게" : "중간에 끊김"),
    pill(g === "ok" || g === "refused" ? (g === "ok" ? "ok" : "info") : "warn", "출처 근거", groundText),
    judge);
  return { strip, judge };
}

function status(r) {
  if (r.badges.grounding === "refused")
    return h("div", { class: "status refused" }, icon("info"), r.refusedBy === "threshold" ? "가진 자료와 거리가 먼 질문이라 추측하지 않았어요." : "관련 조문에 이 질문의 답은 없어서 추측하지 않았어요.");
  if (r.badges.grounding !== "warn") return null;
  const why = [];
  if (r.checks.unknownCitations.length) why.push(`찾은 자료 밖의 조문(${r.checks.unknownCitations.join(", ")})이 언급됐어요`);
  if (r.checks.ungroundedNumbers.length) why.push(`원문에서 확인되지 않은 숫자(${r.checks.ungroundedNumbers.join(", ")})가 있어요`);
  if (!r.citations.length) why.push("근거 조문 표시가 빠졌어요");
  return h("div", { class: "status warn" }, icon("alert"), `${why.join(" · ")}. 오른쪽 원문으로 한 번 더 확인해 주세요.`);
}

// ---------- 완료된 답변 ----------
function renderAnswer(r, q) {
  const s = r.structured;
  const head = h("section", { class: "card head-card" }, h("p", { class: "asked" }, `질문 · ${q}`));
  if (r.refused) {
    head.append(h("span", { class: "label" }, "확인 결과"),
      h("p", { class: "conclusion" }, [s.conclusion, ...s.items].filter(Boolean).map((x) => x.text).join(" ") || "가진 자료에서 답을 찾지 못했어요."));
  } else {
    head.append(h("span", { class: "label" }, "결론"),
      h("p", { class: "conclusion" }, s.conclusion?.text || "", (s.conclusion?.cites || []).map(cite)));
  }
  const { strip, judge } = checkStrip(r);
  head.append(strip);
  const judgeLine = h("p", { class: "judge-line" });
  head.append(judgeLine);
  if (r.weak && !r.refused) head.append(weakNote(r));
  const st = status(r);
  if (st) head.append(st);

  const points = s.items.filter((it) => !it.exception);
  const exceptions = s.items.filter((it) => it.exception);
  const li = (it) => h("li", {}, it.text, it.cites.map(cite));

  const left = h("section", { class: "card col", "aria-label": "답변과 예외" });
  if (r.refused) {
    left.append(h("h3", {}, icon("info"), "이렇게 확인해 보세요"), helpCard());
  } else {
    left.append(
      h("div", { class: "sub" },
        h("h3", {}, icon("list"), "답변"),
        points.length ? h("ul", { class: "points" }, points.map(li)) : h("p", { class: "none" }, "결론 외에 덧붙일 내용은 없어요.")),
      h("div", { class: "sub" },
        h("h3", {}, h("span", { class: "tag" }, "예외"), "이럴 때는 달라요"),
        exceptions.length ? h("ul", { class: "points ex" }, exceptions.map(li)) : h("p", { class: "none" }, "이 답에는 \"다만\" 예외 조건이 없어요.")));
    if (r.badges.grounding === "warn") left.append(h("div", { class: "sub" }, helpCard()));
  }

  const reply = r.refused ? null : h("section", { class: "card reply-card", "aria-label": "고객 회신 메일 초안" });
  result.replaceChildren(backBtn(), head, h("div", { class: "grid" }, left, lawsCard(r.citations)), ...(reply ? [reply] : []),
    h("p", { class: "disclaimer" }, s.disclaimer || "※ 참고용 안내이며 법률 자문이 아닙니다."));
  main.scrollTop = 0;
  return { judge, judgeLine, reply };
}

// ---------- 자동 판정 (LLM-as-a-Judge): 답변 뒤에 따로 부르고, 실패해도 답변은 그대로 ----------
async function runJudge(r, q, ui, state) {
  const set = (cls, value) => { ui.judge.className = `pill ${cls}`; ui.judge.querySelector(".v").textContent = value; };
  set("pending", "판정 중…");
  ui.judgeLine.replaceChildren();
  try {
    const res = await fetch("/api/judge", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ question: q, answer: r.answer, context: r.context }) });
    const j = await res.json().catch(() => ({ ok: false, error: "판정 응답을 읽지 못했어요." }));
    if (!j.ok) throw new Error(j.error || "판정 실패");
    state.judge = j;
    const good = j.grounded && j.noHalluc;
    set(good ? "ok" : "warn", `${j.score}점`);
    ui.judgeLine.replaceChildren(
      h("span", {}, `근거성 ${j.grounded ? "✓" : "✗"} · 지어냄 없음 ${j.noHalluc ? "✓" : "✗"} · [ID] 표시 ${j.cited ? "✓" : "–"} · 거절 ${j.refusal ? "예" : "아니오"}`),
      h("span", { class: "c" }, ` — ${j.comment}`),
      h("span", { class: "m" }, ` (${j.judgeModel})`));
    renderTrace(r, j);
  } catch (e) {
    set("warn", "판정 실패");
    ui.judgeLine.replaceChildren(h("span", {}, `${e.message} 답변은 그대로예요. `),
      h("button", { type: "button", class: "linkish", onclick: () => runJudge(r, q, ui, state) }, "판정 다시 하기"));
  }
}

// ---------- 고객 회신 메일 초안 2개: 답변 뒤에 따로 부르고, 실패해도 답변은 그대로 ----------
// 판매자가 고객 메일을 붙여 넣고 묻는 경우가 많아서, 검증된 답변을 고객에게 보낼 말로 바꿔 제안한다.
async function runReply(r, q, box) {
  if (!box) return;
  const title = h("h3", {}, icon("list"), "고객에게 이렇게 답해 보세요", h("span", { class: "m" }, " · 회신 메일 초안 2가지"));
  box.replaceChildren(title, h("p", { class: "muted" }, "답변을 바탕으로 회신 초안을 쓰는 중…"));
  try {
    const res = await fetch("/api/reply", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ question: q, answer: r.answer }) });
    const d = await res.json().catch(() => ({ ok: false, error: "회신 초안 응답을 읽지 못했어요." }));
    if (!d.ok) throw new Error(d.error || "회신 초안 실패");
    const opt = (o, i) => {
      const full = `제목: ${o.subject}

${o.body}`;
      const copy = h("button", { type: "button", class: "linkish" }, "복사");
      copy.addEventListener("click", async () => { await navigator.clipboard?.writeText(full); copy.textContent = "복사했어요"; setTimeout(() => (copy.textContent = "복사"), 1500); });
      return h("article", { class: "reply-opt" },
        h("div", { class: "reply-top" }, h("span", { class: "tag" }, `${i + 1}안 · ${o.label}`), copy),
        h("p", { class: "reply-subj" }, o.subject),
        h("p", { class: "reply-body" }, o.body));
    };
    box.replaceChildren(title, h("div", { class: "reply-grid" }, d.options.map(opt)),
      h("p", { class: "muted reply-note" }, "보내기 전에 [고객명] 같은 자리표시를 채우고, 주문 상황에 맞는지 꼭 확인해 주세요. 답변에 없는 약속은 넣지 않았어요."));
  } catch (e) {
    box.replaceChildren(title, h("p", { class: "muted" }, `${e.message} 답변은 그대로예요. `,
      h("button", { type: "button", class: "linkish", onclick: () => runReply(r, q, box) }, "다시 만들기")));
  }
}

// 왼쪽 아래: 검색 과정과 판정 입력 (작게, 접힘)
function renderTrace(r, j) {
  const box = $("#trace");
  if (!r?.retrieved?.length && !j) { box.hidden = true; return; }
  box.hidden = false;
  $("summary", box).textContent = r.retrieved.length ? `어떻게 찾았나요 · 조문 ${r.retrieved.length}개 중 ${r.context.length}개 사용` : "판정 기록";
  $("#trace-body").replaceChildren(
    r.expansion?.terms ? h("p", { class: "meta" }, `바꾼 검색어: ${r.expansion.terms}`) : "",
    r.retrieved.length ? h("table", { class: "trace" },
      h("thead", {}, h("tr", {}, h("th", {}, "조문"), h("th", {}, "유사도"), h("th", {}, "찾은 방법"), h("th", {}, "근거"))),
      h("tbody", {}, r.retrieved.map((x) => h("tr", {}, h("td", {}, x.id), h("td", {}, x.cos), h("td", {}, VIA[x.via] || x.via), h("td", {}, r.context.includes(x.id) ? "✓" : ""))))) : "",
    h("p", { class: "meta" }, `질문 유사도 ${r.rawTopCos} (거절 기준 ${r.gate} · 근거 약함 ${r.weakBelow} 미만) · ${(r.ms / 1000).toFixed(1)}초 · ${r.model}`),
    j ? h("button", { type: "button", class: "linkish", onclick: () => navigator.clipboard?.writeText(JSON.stringify({ question: r.question, context: r.context, answer: r.answer, judge: j }, null, 1)) }, "판정 입력 · 결과 JSON 복사") : "");
}

// ---------- 3. 만족도 5단계 (사람 피드백 — 자동 판정과 함께 저장) ----------
function renderRating(r, q, state) {
  const wrap = $("#rate-body");
  if (!r) { wrap.replaceChildren(h("p", { class: "muted" }, "답변을 받은 뒤 평가할 수 있어요.")); return; }
  const post = (score, reason = "") => {
    wrap.replaceChildren(h("p", { class: "thanks" }, icon("check"), score >= 4 ? "도움이 되었다니 다행이에요. 의견 고맙습니다." : "말씀 고맙습니다. 더 나은 답을 만드는 데 쓸게요."),
      state.judge ? h("p", { class: "muted", style: "margin-top:4px" }, `내 평가 ${score}점 · AI 판정 ${state.judge.score}점 — 함께 기록했어요.`) : "");
    fetch("/api/feedback", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ vote: score >= 3 ? "up" : "down", rating: score, reason, question: q, answer: r.answer, citations: r.citations.map((c) => c.id).join(","), grounding: r.badges.grounding, provider: r.provider, judge: state.judge || null }),
    }).catch(() => {});
  };
  const pick = (score, btn) => {
    wrap.querySelectorAll(".faces button").forEach((b) => b.setAttribute("aria-pressed", String(b === btn)));
    if (score >= 3) return post(score);
    const field = h("input", { type: "text", maxlength: "500", placeholder: "아쉬운 점을 적어 주셔도 좋아요", "aria-label": "아쉬운 점" });
    wrap.querySelector(".reasons")?.remove();
    wrap.append(h("div", { class: "reasons" },
      ["내용이 틀린 것 같아요", "근거가 안 맞아요", "답을 안 해 줬어요", "이해하기 어려워요"].map((t) => h("button", { type: "button", class: "chip", onclick: () => post(score, t) }, t)),
      field, h("button", { type: "button", class: "chip", onclick: () => post(score, field.value.trim() || "기타") }, "보내기")));
    field.focus();
  };
  wrap.replaceChildren(h("div", { class: "faces", role: "group", "aria-label": "만족도 5단계" },
    FACES.map((f, n) => h("button", { type: "button", "aria-label": `${n + 1}점 ${f.t}`, title: f.t, "aria-pressed": "false", onclick: (e) => pick(n + 1, e.currentTarget) }, f.e))));
}

// ---------- 질문 보내기: 스트리밍 + 중지 ----------
let controller = null;
const sendLabel = send.innerHTML; // 고정 마크업(아이콘 + "답변 받기")
function setBusy(on) {
  busy = on;
  send.classList.toggle("stop", on);
  if (on) send.replaceChildren(h("span", { class: "sq-stop", "aria-hidden": "true" }), "중지");
  else send.innerHTML = sendLabel;
  send.setAttribute("aria-label", on ? "답변 중지" : "답변 받기");
}
send.addEventListener("click", (e) => {
  if (!busy) return;
  e.preventDefault();
  controller?.abort();
});

function errorCard(msg, q) {
  result.replaceChildren(backBtn(), h("div", { class: "notice", role: "alert" }, h("p", {}, h("b", {}, "불편을 드려 죄송해요.")), h("p", {}, msg),
    h("button", { type: "button", class: "back", style: "margin-top:12px", onclick: () => submit(q) }, "다시 시도")));
}

// SSE 읽기: "event: 이름\ndata: JSON\n\n"
async function readEvents(res, on) {
  const reader = res.body.getReader();
  const dec = new TextDecoder();
  let buf = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let cut;
    while ((cut = buf.indexOf("\n\n")) >= 0) {
      const raw = buf.slice(0, cut);
      buf = buf.slice(cut + 2);
      const ev = raw.match(/^event: (.+)$/m)?.[1];
      const data = raw.match(/^data: (.*)$/m)?.[1];
      if (ev && data) on(ev, JSON.parse(data));
    }
  }
}

async function submit(text) {
  const q = String(text || "").trim();
  if (q.length < 2 || busy) return;
  setBusy(true);
  controller = new AbortController();
  renderRating(null);
  renderTrace(null);
  placeRate();
  const stopTimer = waiting(q);
  document.body.classList.add("has-result");
  setView("answer");
  let meta = null, partial = "", append = null, final = null, failed = null;
  try {
    const res = await fetch("/api/ask", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ question: q, stream: true }), signal: controller.signal });
    if (!res.ok || !(res.headers.get("content-type") || "").includes("event-stream")) {
      const r = await res.json().catch(() => ({ error: "응답을 읽지 못했어요." }));
      throw Object.assign(new Error(r.error || "잠시 후 다시 시도해 주세요."), { shown: true });
    }
    await readEvents(res, (ev, d) => {
      if (ev === "meta") {
        meta = d;
        stopTimer();
        if (!d.refused) append = renderLive(d, q);
      } else if (ev === "delta") {
        partial += d.t;
        append?.(d.t);
      } else if (ev === "done") final = d;
      else if (ev === "error") failed = d.error;
    });
    stopTimer();
    if (final) {
      const state = { judge: null };
      const ui = renderAnswer(final, q);
      renderRating(final, q, state);
      renderTrace(final);
      placeRate();
      $("#provider").textContent = final.provider === "workers" ? "Cloudflare Workers AI" : "Google Gemini";
      runJudge(final, q, ui, state);
      runReply(final, q, ui.reply);
    } else errorCard(failed || "답변이 중간에 끊겼어요. 다시 시도해 주세요.", q);
  } catch (e) {
    stopTimer();
    if (e.name === "AbortError") renderStopped(partial, meta, q);
    else errorCard(e.shown ? e.message : "연결이 잠시 원활하지 않아요. 인터넷 연결을 확인하고 다시 시도해 주세요.", q);
  } finally {
    controller = null;
    setBusy(false);
  }
}
