"""서류 발급 계획 승인 에이전트 (LangGraph + SqliteSaver + interrupt).

  plan    LLM이 요청을 읽고 카탈로그 안에서 서류 계획을 짠다      (LLM 호출은 여기에만 있다)
  gate    코드가 멈춤 기준을 계산한다                             (gate.py)
  review  interrupt 로 멈추고 담당자의 답을 받는다                 (LLM 호출·발송 없음)
  rejudge 담당자 지시를 State에 넣고 plan으로 돌아간다 (두 번까지)
  issue   인증 요청 발송·결제·발급 요청을 보낸다                   (바깥으로 나가는 유일한 노드)
  reject  반려로 끝낸다

결과가 바깥으로 나가는 issue 바로 앞에 review가 있다. review는 이어갈 때 처음부터 다시 실행되므로,
LLM 호출(plan)과 발송(issue)은 review 밖에 두었다.
"""
import operator
import sqlite3
import threading
import time
import uuid
from typing import Annotated, TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

import issuer
from catalog import documents, effects
from config import CHECKPOINT_DB, GATE_PRESET, MAX_REJUDGE, MOCK, PLAN_MODEL
from gate import CRITERIA, check, decide
from planner import make_plan

ACTIONS = {"approve": "승인", "edit": "수정 후 승인", "reject": "반려", "rejudge": "다시 판정"}


class State(TypedDict, total=False):
    request: dict
    plan: dict
    usage: Annotated[list, operator.add]          # LLM 호출마다 한 줄 (호출 수 = 길이)
    hits: dict                                     # 기준별 걸린 이유 (전체)
    stop_reasons: list                             # 운영 기준 묶음으로 멈춘 이유
    instructions: Annotated[list, operator.add]   # 다시 판정 지시
    rejudge: int
    answer: dict
    final_docs: list
    receipt: dict
    status: str
    events: Annotated[list, operator.add]


def now():
    return time.strftime("%H:%M:%S")


def plan_node(state: State) -> dict:
    plan, usage = make_plan(state["request"], state.get("instructions") or None)
    return {"plan": plan, "usage": [usage], "status": "계획됨",
            "events": [{"t": now(), "node": "plan", "text": f"LLM 계획 {len(plan['docs'])}종 ({usage['model']}, {usage['sec']}초)"}]}


def gate_node(state: State) -> dict:
    hits = check(state["plan"], state["request"])
    reasons = decide(hits, state.get("request", {}).get("preset") or GATE_PRESET)
    if state.get("rejudge"):
        reasons = reasons + ["R"]          # 다시 판정한 계획은 기준과 상관없이 사람에게 다시 보인다
    text = "멈춤: " + ", ".join(reasons) if reasons else "기준에 걸리지 않아 자동 처리"
    return {"hits": hits, "stop_reasons": reasons, "status": "승인 대기" if reasons else "자동 처리",
            "events": [{"t": now(), "node": "gate", "text": text}]}


def after_gate(state: State) -> str:
    return "review" if state["stop_reasons"] else "issue"


def review_payload(state: State) -> dict:
    """승인 화면에 보낼 내용: 입력 원문, LLM 결과와 근거, 멈춘 이유, 통과시키면 일어날 일."""
    hits = state["hits"]
    reasons = [{"id": c, "name": CRITERIA[c][0] if c in CRITERIA else "다시 판정한 계획",
                "detail": hits.get(c, "담당자 지시로 다시 짠 계획이라 다시 확인한다")} for c in state["stop_reasons"]]
    return {"request": state["request"], "plan": state["plan"], "reasons": reasons,
            "effects": effects(state["plan"]["docs"], state["request"]["subjects"]),
            "rejudge_left": MAX_REJUDGE - (state.get("rejudge") or 0)}


def review_node(state: State) -> dict:
    # 여기서 멈춘다. 이어갈 때 이 노드는 처음부터 다시 실행되므로 LLM 호출·발송을 두지 않는다.
    ans = interrupt(review_payload(state))
    act = ans.get("action")
    if act not in ACTIONS:
        act, ans = "reject", {"action": "reject", "note": f"알 수 없는 응답 {ans!r}"}
    docs = state["plan"]["docs"]
    if act == "edit":
        cat = documents()
        tokens = {s["token"] for s in state["request"]["subjects"]}
        removed = set(ans.get("remove") or [])
        docs = [d for d in docs if d["code"] not in removed]
        for a in ans.get("add") or []:
            if a.get("code") in cat and a.get("subject") in tokens and a["code"] not in [d["code"] for d in docs]:
                docs.append({"code": a["code"], "subject": a["subject"], "reason": "담당자가 추가", "source": "메모"})
    text = ACTIONS[act] + (f" — {ans.get('note') or ans.get('instruction') or ''}".rstrip(" —"))
    return {"answer": ans, "final_docs": docs, "events": [{"t": now(), "node": "review", "text": text}]}


def after_review(state: State) -> str:
    act = state["answer"]["action"]
    if act in ("approve", "edit"):
        return "issue"
    if act == "rejudge":
        return "rejudge" if (state.get("rejudge") or 0) < MAX_REJUDGE else "reject"
    return "reject"


def rejudge_node(state: State) -> dict:
    n = (state.get("rejudge") or 0) + 1
    ins = state["answer"].get("instruction") or "계획을 다시 검토해 주세요"
    return {"rejudge": n, "instructions": [ins],
            "events": [{"t": now(), "node": "rejudge", "text": f"다시 판정 {n}/{MAX_REJUDGE}: {ins}"}]}


def issue_node(state: State, config) -> dict:
    tid = config["configurable"]["thread_id"]
    docs = state.get("final_docs") or state["plan"]["docs"]
    by = "자동 처리" if not state.get("answer") else ACTIONS[state["answer"]["action"]]
    receipt = issuer.send(tid, state["request"], docs, by)
    return {"receipt": receipt, "final_docs": docs, "status": "발급 요청 보냄",
            "events": [{"t": now(), "node": "issue",
                        "text": f"인증 요청 {len(receipt['auth_requests'])}명 · 결제 {receipt['payment_won']:,}원 · 발급 {len(receipt['issue_docs'])}종"}]}


def reject_node(state: State) -> dict:
    ans = state.get("answer") or {}
    if ans.get("action") == "rejudge":
        text = f"다시 판정 상한({MAX_REJUDGE}번)을 넘어 반려"
    else:
        text = "반려" + (f" — {ans.get('note')}" if ans.get("note") else "")
    return {"status": "반려", "events": [{"t": now(), "node": "reject", "text": text}]}


def build(checkpointer):
    g = StateGraph(State)
    g.add_node("plan", plan_node)
    g.add_node("gate", gate_node)
    g.add_node("review", review_node)
    g.add_node("rejudge", rejudge_node)
    g.add_node("issue", issue_node)
    g.add_node("reject", reject_node)
    g.add_edge(START, "plan")
    g.add_edge("plan", "gate")
    g.add_conditional_edges("gate", after_gate, ["review", "issue"])
    g.add_conditional_edges("review", after_review, ["issue", "rejudge", "reject"])
    g.add_edge("rejudge", "plan")
    g.add_edge("issue", END)
    g.add_edge("reject", END)
    return g.compile(checkpointer=checkpointer)


class Agent:
    """체크포인터 파일 하나를 여는 에이전트. 화면(app.py)과 run_demo.py가 쓴다."""

    def __init__(self, db_path=CHECKPOINT_DB):
        self.db_path = str(db_path)
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self.saver = SqliteSaver(self.conn)
        self.app = build(self.saver)
        self.lock = threading.Lock()

    def close(self):
        self.conn.close()

    @staticmethod
    def cfg(tid):
        return {"configurable": {"thread_id": tid}}

    def start(self, request: dict, thread_id: str | None = None) -> str:
        tid = thread_id or time.strftime("REQ-%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
        request = {**request, "received": time.strftime("%Y-%m-%d %H:%M:%S")}
        with self.lock:
            self.app.invoke({"request": request, "rejudge": 0,
                             "events": [{"t": now(), "node": "start", "text": "요청 접수"}]}, self.cfg(tid))
        return tid

    def resume(self, tid: str, answer: dict) -> None:
        with self.lock:
            snap = self.app.get_state(self.cfg(tid))
            if "review" not in snap.next:
                raise ValueError("이 요청은 승인을 기다리고 있지 않습니다")
            self.app.invoke(Command(resume=answer), self.cfg(tid))

    def snapshot(self, tid: str) -> dict:
        snap = self.app.get_state(self.cfg(tid))
        v = dict(snap.values)
        payload = None
        for t in snap.tasks:
            for i in t.interrupts:
                payload = i.value
        v.update(thread_id=tid, next=list(snap.next), waiting=payload is not None, payload=payload,
                 llm_calls=len(v.get("usage") or []))
        return v

    def thread_ids(self) -> list[str]:
        try:
            rows = self.conn.execute("SELECT thread_id, MAX(rowid) FROM checkpoints GROUP BY thread_id ORDER BY 2 DESC").fetchall()
        except sqlite3.OperationalError:
            return []
        return [r[0] for r in rows]

    def listing(self) -> list[dict]:
        out = []
        for tid in self.thread_ids():
            v = self.snapshot(tid)
            req = v.get("request") or {}
            out.append({"thread_id": tid, "status": v.get("status"), "waiting": v["waiting"],
                        "purpose_text": req.get("purpose_text"), "received": req.get("received"),
                        "reasons": v.get("stop_reasons") or [], "docs": len((v.get("final_docs") or (v.get("plan") or {}).get("docs") or [])),
                        "llm_calls": v["llm_calls"]})
        return out


MODE = "견본 모드 (키 없음, 규칙으로 흉내)" if MOCK else f"실제 LLM ({PLAN_MODEL})"
