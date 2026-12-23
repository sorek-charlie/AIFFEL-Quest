"""업무 메시지 라우터 — 전체 흐름 (LangGraph).

  전처리(개인정보 가리기) → 규칙 필터 ─┬─(확실)──────────────┐
                                       └─(애매)→ LLM 투표 5번 ┴→ 넘기기 판단 ─┬→ 범주별 처리 → 결과 검증 ─┬→ 끝
                                                                              │                ↑ 1번 다시 ┘│
                                                                              └→ 확인 필요(사람) ←──────────┘
- 글자가 같은 질문은 저장된 결과를 그대로 돌려준다.
- 규칙이 일정·지출로 확정하지 않은 메시지는 먼저 저장된 기록 100건에서 같은 질문을 찾는다(recall, core/memory.py).
- 범주를 고르는 노드(규칙·LLM)와 넘길지 정하는 노드(handoff_gate)를 나눴다.
  넘기는 기준(τ, 위험 단어, 금액 한도)을 바꿔도 분류 프롬프트는 그대로다.
- 확신도는 LLM이 스스로 적은 값이 아니라, 같은 질문에 5번 투표시켜 같은 답이 나온 비율이다.
- 사람에게 넘기는 일은 결과 문장이 아니라 그래프의 경로(human_queue)다.

실행: python agent.py "내일 오후 3시 김포 현장 미팅 잡아 줘"
"""
import json
import sys
import time
from collections import Counter
from typing import Optional, TypedDict

from langgraph.graph import END, StateGraph

from core import config, handlers, memory, rules
from core.llm import cost_usd, get_llm

ALIASES = {"설비기술": "설비 기술", "설비": "설비 기술", "범위밖": "범위 밖", "기타": "범위 밖", "지원 사업": "지원사업"}


def norm_label(s):
    s = (s or "").strip().strip('"')
    s = ALIASES.get(s.replace(" ", ""), ALIASES.get(s, s))
    return s if s in config.LABELS else config.OUT


VOTE_CACHE = None  # 평가할 때 evaluate.py가 dict를 넣는다(같은 문장을 다시 부르지 않음)


def vote(text, prompt_name=None, n=None, llm=None, costs=None):
    """LLM에게 같은 질문을 n번 묻고, 많이 나온 답과 그 비율(확신도)을 돌려준다."""
    n = n or config.VOTES
    system = config.prompt(prompt_name or config.ROUTER_PROMPT)
    key = None
    if VOTE_CACHE is not None:
        import hashlib
        key = hashlib.sha1(f"{config.LLM_PROVIDER}|{config.MODEL_ROUTER}|{n}|{config.VOTE_TEMPERATURE}|{system}|{text}".encode()).hexdigest()
        if key in VOTE_CACHE:
            v = dict(VOTE_CACHE[key], cached=True)
            if costs is not None:
                costs.append({"step": "LLM 투표", "model": v["model"], "prompt": v["usage"]["prompt"], "completion": v["usage"]["completion"],
                              "usd": cost_usd(v["model"], v["usage"]), "ms": v["ms"], "used": {"cached": True}})
            return v
    llm = llm or get_llm()
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": text}]
    r = llm.call(model=config.MODEL_ROUTER, messages=msgs, temperature=config.VOTE_TEMPERATURE, n=n,
                 json_mode=True, max_tokens=150)
    if costs is not None:
        costs.append({"step": "LLM 투표", "model": r.model, "prompt": r.usage["prompt"], "completion": r.usage["completion"],
                      "usd": cost_usd(r.model, r.usage), "ms": r.ms, "used": r.used})
    votes, second = [], Counter()
    for i in range(len(r.contents)):
        j = r.json(i)
        votes.append(norm_label(j.get("category")))
        for s in j.get("secondary") or []:
            second[norm_label(s)] += 1
    tally = Counter(votes)
    top = max(tally.values())
    tied = [c for c in tally if tally[c] == top]
    cat = config.OUT if config.OUT in tied else next(c for c in config.PRIORITY if c in tied)
    sec = [c for c, k in second.items() if k * 2 >= len(votes) and c not in (cat, config.OUT)]
    out = {"votes": votes, "category": cat, "confidence": round(top / len(votes), 3), "secondary": sec,
           "ms": r.ms, "usage": r.usage, "model": r.model}
    if key is not None:
        VOTE_CACHE[key] = out
    return out


class GraphState(TypedDict, total=False):
    message: str
    cfg: dict
    masked: str
    rule_hits: list
    votes: Optional[list]
    secondary: list
    category: str
    confidence: float
    source: str
    handoff: bool
    reason: str
    extra: str
    result: Optional[dict]
    checks: list
    retries: int
    feedback: str
    trace: list
    costs: list
    total_ms: int


def _ms(t0):
    return max(1, int((time.perf_counter() - t0) * 1000))


def _cfg(s, k):
    defaults = {"rules": config.RULES_VERSION, "prompt": config.ROUTER_PROMPT, "tau": config.TAU, "memory": True}
    return (s.get("cfg") or {}).get(k, defaults[k])


# ── 노드
def normalize(s):
    t0 = time.perf_counter()
    masked, n = rules.mask(s["message"].strip())
    step = {"step": "전처리", "note": f"개인정보 {n}개 가림" if n else "가릴 개인정보 없음", "ms": _ms(t0)}
    return {"masked": masked, "trace": [step], "costs": [], "retries": 0, "feedback": "", "handoff": False,
            "reason": "", "extra": "", "votes": None, "secondary": [], "result": None, "checks": []}


def rule_router(s):
    t0 = time.perf_counter()
    cat, hits, note = rules.rule_route(s["masked"], _cfg(s, "rules"))
    out = {"rule_hits": hits, "trace": s["trace"] + [{"step": "규칙 필터", "note": note, "ms": _ms(t0)}]}
    if cat:
        out.update(category=cat, confidence=1.0, source="rule")
        if len(hits) > 1:
            out["extra"] = f"추가 요청 있음: {' · '.join(hits[1:])} (우선순위가 높은 하나만 처리)"
    return out


def recall(s):
    """저장된 기록에서 같은 질문을 찾는다. 못 찾으면 원래 흐름으로 간다."""
    costs = list(s["costs"])
    same = memory.exact(s["masked"])
    if same:  # 똑같은 질문은 똑같은 답
        return {"category": same["category"], "confidence": 1.0, "source": "memory", "extra": "",
                "result": dict(same["result"], from_record=same["masked"]), "checks": same["checks"],
                "trace": s["trace"] + [{"step": "비슷한 기록 찾기", "note": "똑같은 질문 — 저장된 답 사용", "ms": 1}]}
    if s.get("source") == "rule" and s["category"] in ("일정", "지출"):
        return {}
    rec, conf, votes, ms = memory.find(s["masked"], get_llm(), costs)
    step = {"step": "비슷한 기록 찾기", "ms": ms}
    if votes:
        step["votes"] = votes
    reuse = rec and rec["category"] not in ("일정", "지출")
    if not rec or conf < (0.8 if reuse else _cfg(s, "tau")):  # 저장된 답은 5표 중 4표 이상 같을 때만 쓴다
        return {"costs": costs, "trace": s["trace"] + [dict(step, note="같은 질문 없음")]}
    out = {"category": rec["category"], "confidence": conf, "source": "memory", "extra": "", "costs": costs}
    if not reuse:  # 날짜·금액은 새 메시지로 다시 처리한다
        return dict(out, trace=s["trace"] + [dict(step, note=f"같은 종류: {rec['masked']} — 값은 새로 읽음")])
    return dict(out, result=dict(rec["result"], from_record=rec["masked"]),
                trace=s["trace"] + [dict(step, note=f"저장된 답 사용: {rec['masked']}")])


def llm_router(s):
    costs = list(s["costs"])
    v = vote(s["masked"], _cfg(s, "prompt"), costs=costs)
    k = v["votes"].count(v["category"])
    step = {"step": f"LLM 투표 · {config.model_tier(v['model'])}", "note": f"{k} / {len(v['votes'])} 같은 답 ({v['category']})",
            "ms": v["ms"], "votes": [x == v["category"] for x in v["votes"]]}
    extra = f"추가 요청 있음: {' · '.join(v['secondary'])} (우선순위가 높은 하나만 처리)" if v["secondary"] else ""
    return {"category": v["category"], "confidence": v["confidence"], "source": "llm", "votes": v["votes"],
            "secondary": v["secondary"], "extra": extra, "costs": costs, "trace": s["trace"] + [step]}


def handoff_gate(s):
    tau = _cfg(s, "tau")
    pct = round(s["confidence"] * 100)
    risk = rules.risk_hit(s["masked"])
    reason = ""
    if risk:
        reason = f"위험 단어('{risk}')가 있어 사람이 먼저 확인"
    elif s["confidence"] < tau:
        reason = f"확신도 {pct}%가 기준 {round(tau * 100)}%보다 낮음"
    elif s["category"] == config.OUT:
        reason = "업무 범위 밖 요청"
    step = {"step": "넘기기 판단", "note": reason or f"통과 (기준 τ {tau})", "ms": 1, "state": "hold" if reason else ""}
    return {"handoff": bool(reason), "reason": reason, "trace": s["trace"] + [step]}


def handle(s):
    t0 = time.perf_counter()
    costs = list(s["costs"])
    res, checks, hand = handlers.HANDLERS[s["category"]](s["masked"], get_llm(), costs, s.get("feedback", ""))
    label = "범주 처리" + (" · 다시" if s.get("retries") else "")
    step = {"step": f"{label} · {res['model']}", "note": f"도구 {res['tool']}", "ms": _ms(t0)}
    out = {"result": res, "checks": checks, "costs": costs, "trace": s["trace"] + [step]}
    if hand:
        out.update(handoff=True, reason=hand)
    return out


def verify(s):
    if s.get("handoff"):
        step = {"step": "결과 검증", "note": s["reason"], "ms": 1, "state": "hold"}
        return {"trace": s["trace"] + [step]}
    failed = [c for c in s["checks"] if not c["ok"]]
    if not failed:
        step = {"step": "결과 검증", "note": f"검사 {len(s['checks'])}개 모두 통과", "ms": 1}
        return {"trace": s["trace"] + [step]}
    notes = "; ".join(f"{c['name']} ({c['note']})" for c in failed)
    if s.get("retries", 0) < 1:
        fb = f"\n\n(이전 결과가 검증에서 걸렸습니다: {notes}. 입력과 근거에 있는 값만 쓰세요.)"
        step = {"step": "결과 검증", "note": f"걸림 — 한 번 다시 만듦: {notes}", "ms": 1, "state": "hold"}
        return {"retries": s.get("retries", 0) + 1, "feedback": fb, "trace": s["trace"] + [step]}
    step = {"step": "결과 검증", "note": f"다시 만들어도 걸림: {notes}", "ms": 1, "state": "hold"}
    return {"handoff": True, "reason": f"검증 실패 — {notes}", "trace": s["trace"] + [step]}


def human_queue(s):
    step = {"step": "확인 필요 목록", "note": "처리하지 않고 담당자에게", "ms": 1, "state": "hold"}
    return {"trace": s["trace"] + [step]}


def finish(s):
    return {}


# ── 갈림길
def after_rules(s):
    fixed = s.get("source") == "rule"
    if _cfg(s, "memory") and not rules.risk_hit(s["masked"]):
        return "recall"
    return "handoff_gate" if fixed else "llm_router"


def after_recall(s):
    if s.get("result"):
        return "finish"
    return "handoff_gate" if s.get("source") else "llm_router"


def after_gate(s):
    return "human_queue" if s["handoff"] else "handle"


def after_verify(s):
    if s.get("handoff"):
        return "human_queue"
    if s.get("feedback") and any(not c["ok"] for c in s["checks"]):
        return "handle"
    return "finish"


def build():
    g = StateGraph(GraphState)
    for name, fn in [("normalize", normalize), ("rule_router", rule_router), ("recall", recall), ("llm_router", llm_router),
                     ("handoff_gate", handoff_gate), ("handle", handle), ("verify", verify),
                     ("human_queue", human_queue), ("finish", finish)]:
        g.add_node(name, fn)
    g.set_entry_point("normalize")
    g.add_edge("normalize", "rule_router")
    g.add_conditional_edges("rule_router", after_rules, {"recall": "recall", "llm_router": "llm_router", "handoff_gate": "handoff_gate"})
    g.add_conditional_edges("recall", after_recall, {"finish": "finish", "llm_router": "llm_router", "handoff_gate": "handoff_gate"})
    g.add_edge("llm_router", "handoff_gate")
    g.add_conditional_edges("handoff_gate", after_gate, {"human_queue": "human_queue", "handle": "handle"})
    g.add_edge("handle", "verify")
    g.add_conditional_edges("verify", after_verify, {"handle": "handle", "human_queue": "human_queue", "finish": "finish"})
    g.add_edge("human_queue", END)
    g.add_edge("finish", END)
    return g.compile()


GRAPH = build()


def run(message: str, cfg: Optional[dict] = None) -> dict:
    t0 = time.perf_counter()
    s = GRAPH.invoke({"message": message, "cfg": cfg or {}})
    s["total_ms"] = _ms(t0)
    return s


def to_api(s: dict, run_id=None) -> dict:
    """화면(web/app.js)이 기대하는 모양으로 바꾼다."""
    c = s.get("costs", [])
    usd = [x["usd"] for x in c if x.get("usd") is not None]
    return {
        "run_id": run_id, "category": s["category"], "confidence": s["confidence"], "source": s["source"],
        "votes": s.get("votes"), "handoff": s["handoff"], "reason": s["reason"], "extra": s.get("extra", ""),
        "masked": s["masked"], "result": s.get("result"), "checks": s.get("checks", []), "trace": s["trace"],
        "cost": {"calls": len(c), "prompt_tokens": sum(x["prompt"] for x in c), "completion_tokens": sum(x["completion"] for x in c),
                 "usd": round(sum(usd), 6) if len(usd) == len(c) else None, "llm_ms": sum(x["ms"] for x in c)},
        "total_ms": s.get("total_ms"),
    }


def mermaid():
    return GRAPH.get_graph().draw_mermaid()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print('사용법: python agent.py "메시지"   |   python agent.py --mermaid')
        sys.exit(1)
    if sys.argv[1] == "--mermaid":
        print(mermaid())
        sys.exit(0)
    out = to_api(run(" ".join(sys.argv[1:])))
    print(json.dumps(out, ensure_ascii=False, indent=2, default=str))
