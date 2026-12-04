// 고객 회신 메일 초안 2개: 판매자가 고객의 항의 · 요청 메일을 붙여 넣고 물으면, 검증된 답변을 바탕으로 고객에게 보낼 회신을 제안한다.
// 새 사실을 만들지 않도록 [답변]과 그 답변이 인용한 조문 원문만 근거로 준다. 조문 ID([전상법-17])는 고객이 읽을 수 있는 법령명 · 조문으로 바꿔 준다.
import { idsIn, textOf, sourceOf } from "./rag.mjs";

export const REPLY_STYLES = [
  { key: "warm", label: "공감 먼저", hint: "고객의 불편에 먼저 공감하고, 판매자가 할 수 있는 일(대안 · 다음 절차)을 부드럽게 안내한다." },
  { key: "clear", label: "결론 먼저", hint: "첫 문단에 결론을 분명히 쓰고, 근거와 다음 절차를 짧은 문단으로 논리적으로 정리한다." },
];

export const REPLY_RULES = `너는 한국 온라인 판매자 대신 고객에게 보낼 회신 이메일 초안을 쓴다. [고객 메일 · 질문], [판매자용 답변], [근거 조문 원문]을 읽고 JSON 하나만 출력한다.
규칙:
1. 내용은 [판매자용 답변]과 [근거 조문 원문]에 있는 것만 쓴다. 답변에 없는 기간 · 금액 · 절차 · 보상은 새로 약속하지 않는다.
2. 부드럽고 정중한 존댓말로, 논리적이고 명료하게 쓴다. 고객을 탓하거나 겁주지 않는다. 법률 용어는 쉬운 말로 풀어 쓴다.
3. 법 근거는 대괄호 ID 대신 [조문 이름표]의 법령명 · 조문으로 쓴다 (예: 전자상거래법 제17조). 근거는 한두 번만 언급한다.
4. 판매자용 답변에 "가진 자료에 없다"고 한 부분은 회신에서 단정하지 않고 "확인 후 다시 안내드리겠습니다"로 쓴다.
5. 고객 이름 · 상점 이름 · 주문번호 등 모르는 값은 [고객명] [상점명] [주문번호]처럼 대괄호 자리표시로 둔다.
6. 결론의 방향(가능 · 불가 · 조건부)과 원칙 · 예외의 관계는 [판매자용 답변]과 정확히 같게 쓴다. "~할 수 없다"를 "~에 해당하지 않는다"처럼 바꿔 쓰다가 뜻이 뒤집히지 않게, 법 효과를 설명하는 문장은 답변의 표현을 최대한 그대로 따른다.
7. 두 가지 문체로 각각 하나씩 쓴다. 본문은 인사 → 본문 → 맺음 순서로 6~10문장, 문단 사이에는 빈 줄(

)을 넣는다. 제목은 25자 이내.
출력 형식: {"options":[{"style":"warm","subject":"...","body":"..."},{"style":"clear","subject":"...","body":"..."}]}`;

// [전상법-17] → "전자상거래 등에서의 소비자보호에 관한 법률 제17조" (합친 청크여도 조문 ID 자체에서 조문 번호를 만든다)
export function labelOf(id) {
  const s = sourceOf(id);
  if (!s) return null;
  const n = id.split("-")[1];
  const art = n.includes("의") ? `제${n.split("의")[0]}조의${n.split("의")[1]}` : `제${n}조`;
  return `${s.law.trim()} ${art}`;
}

/**
 * @param {{question:string, answer:string}} input 검증까지 끝난 답변(/api/ask done)
 * @param {{generate: Function}} ai
 */
export async function draftReplies({ question, answer }, ai) {
  const ids = idsIn(answer).slice(0, 8);
  const labels = ids.map((id) => [id, labelOf(id)]).filter(([, l]) => l);
  const source = ids.map(textOf).filter(Boolean).join("\n\n") || "(없음)";
  const styles = REPLY_STYLES.map((s) => `- ${s.key} (${s.label}): ${s.hint}`).join("\n");
  const prompt = `[문체]\n${styles}\n\n[조문 이름표]\n${labels.map(([id, l]) => `${id} = ${l}`).join("\n") || "(없음)"}\n\n[고객 메일 · 질문]\n${question}\n\n[판매자용 답변]\n${answer}\n\n[근거 조문 원문]\n${source}`;
  const { text, model } = await ai.generate(REPLY_RULES, prompt, { maxTokens: 1600, temperature: 0.3, json: true });
  const m = text.match(/\{[\s\S]*\}/);
  if (!m) throw new Error("회신 초안 응답이 JSON이 아님");
  const list = Array.isArray(JSON.parse(m[0]).options) ? JSON.parse(m[0]).options : [];
  const options = REPLY_STYLES.map((s, i) => {
    const o = list.find((x) => x?.style === s.key) || list[i] || {};
    // 모델이 대괄호 ID를 그대로 남기면 이름표로 바꾼다
    const fix = (t) => String(t || "").replace(/\[([가-힣]{3}-\d+(?:의\d+)?)\]/g, (all, id) => labelOf(id) || all).trim();
    return { style: s.key, label: s.label, subject: fix(o.subject).slice(0, 60), body: fix(o.body).slice(0, 3000) };
  }).filter((o) => o.body);
  if (!options.length) throw new Error("회신 초안이 비어 있음");
  return { options, model, cited: labels.map(([, l]) => l) };
}
