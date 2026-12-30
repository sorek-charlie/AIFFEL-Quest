"""에이전트 팀: plan → worker × N (Send, 동시에) → review → (다시 맡기기 한 번) → synthesize

  python graph.py "전기분해로 침출수의 암모니아성 질소를 줄이는 특허의 운전 조건"
"""
import json
import operator
import sys
import time
import uuid
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

import config as C
from agents import PROGRESS, coordinator_plan, coordinator_summary, log, run_worker
from checks import build_matrix, latest, param_ranges, ranges_text, review_attempt, summary_numbers, table_text


class TeamState(TypedDict, total=False):
    question: str
    run_id: str
    t0: float
    plan: dict
    tasks: list[dict]
    results: Annotated[list[dict], operator.add]   # 워커가 돌려준 것 (다시 맡긴 결과도 덮어쓰지 않고 함께 남긴다)
    reviews: Annotated[list[dict], operator.add]
    redo: list[dict]
    final: dict


class WorkerState(TypedDict):
    question: str
    run_id: str
    task: dict
    others: list[str]
    attempt: int
    feedback: str


def plan_node(state: TeamState):
    log(state["run_id"], kind="start", who="plan", title="기획")
    p = coordinator_plan(state["question"], state["run_id"])
    log(state["run_id"], kind="end", who="plan", tasks=len(p["tasks"]))
    return {"plan": p, "tasks": p["tasks"]}


def _send(state: TeamState, task: dict, attempt: int, feedback: str = "") -> Send:
    others = [f"{t['title']}" for t in state["tasks"] if t["tid"] != task["tid"]]
    return Send("worker", {"question": state["question"], "run_id": state["run_id"], "task": task,
                           "others": others, "attempt": attempt, "feedback": feedback})


def fan_out(state: TeamState):
    if not state["tasks"]:
        return "synthesize"
    return [_send(state, t, 1) for t in state["tasks"]]


def worker_node(ws: WorkerState):
    res = run_worker(ws["question"], ws["task"], ws["others"], ws["attempt"], ws["feedback"], ws["run_id"])
    return {"results": [res]}


def review_node(state: TeamState):
    log(state["run_id"], kind="start", who="review", title="점검")
    done = {(r["tid"], r["attempt"]) for r in state.get("reviews", [])}
    new = [review_attempt(r) for r in latest(state["results"]).values() if (r["tid"], r["attempt"]) not in done]
    redo = [{"tid": v["tid"], "feedback": "\n".join(v["reasons"])} for v in new if v["redo"]]
    log(state["run_id"], kind="end", who="review", redo=[r["tid"] for r in redo])
    return {"reviews": new, "redo": redo}


def route_review(state: TeamState):
    if state.get("redo"):
        by = {t["tid"]: t for t in state["tasks"]}
        return [_send(state, by[r["tid"]], 2, r["feedback"]) for r in state["redo"]]
    return "synthesize"


def synthesize_node(state: TeamState):
    log(state["run_id"], kind="start", who="synthesize", title="종합")
    last = latest(state.get("results", []))
    rows = [(row, f"{r['tid']}#{r['attempt']}") for r in last.values() for row in r["rows"]]
    matrix = build_matrix(rows)
    ranges = param_ranges(matrix)
    s = coordinator_summary(state["question"], table_text(matrix), ranges_text(ranges))
    check = summary_numbers(s["text"], matrix, ranges)
    log(state["run_id"], kind="end", who="synthesize")
    return {"final": {"summary": s["text"], "summary_check": check, "matrix": matrix, "ranges": ranges,
                      "usage": s["usage"], "cost": s["cost"]}}


def build_graph():
    g = StateGraph(TeamState)
    g.add_node("plan", plan_node)
    g.add_node("worker", worker_node)
    g.add_node("review", review_node)
    g.add_node("synthesize", synthesize_node)
    g.add_edge(START, "plan")
    g.add_conditional_edges("plan", fan_out, ["worker", "synthesize"])
    g.add_edge("worker", "review")
    g.add_conditional_edges("review", route_review, ["worker", "synthesize"])
    g.add_edge("synthesize", END)
    return g.compile()


GRAPH = None


def run_team(question: str, run_id: str | None = None) -> dict:
    """팀을 한 번 돌리고, 화면과 비교에 쓸 기록을 한 덩어리로 돌려준다."""
    global GRAPH
    GRAPH = GRAPH or build_graph()
    run_id = run_id or uuid.uuid4().hex[:10]
    t0 = time.time()
    log(run_id, kind="run", who="team", question=question)
    st = GRAPH.invoke({"question": question, "run_id": run_id, "t0": t0, "results": [], "reviews": []},
                      config={"recursion_limit": 30, "max_concurrency": C.MAX_TASKS})
    t1 = time.time()
    p, fin = st["plan"], st.get("final", {})
    workers = sorted(st.get("results", []), key=lambda r: (r["tid"], r["attempt"]))
    tin = p["usage"]["in"] + fin.get("usage", {}).get("in", 0) + sum(w["usage"]["in"] for w in workers)
    tout = p["usage"]["out"] + fin.get("usage", {}).get("out", 0) + sum(w["usage"]["out"] for w in workers)
    rec = {
        "run_id": run_id, "system": "team", "question": question, "started": t0, "seconds": round(t1 - t0, 1),
        "models": {"coordinator": C.BIG_MODEL, "worker": C.SMALL_MODEL}, "mock": C.MOCK,
        "plan": {k: p[k] for k in ("queries", "candidates", "skipped", "reason", "search_calls", "seconds", "usage", "cost")},
        "tasks": st.get("tasks", []),
        "workers": [{k: v for k, v in w.items()} | {"start": round(w["start"] - t0, 2), "end": round(w["end"] - t0, 2)} for w in workers],
        "reviews": st.get("reviews", []),
        "final": fin,
        "tool_calls": {"search": p["search_calls"], "read": sum(w["read_calls"] for w in workers)},
        "tokens": {"in": tin, "out": tout},
        "cost": round(p["cost"] + fin.get("cost", 0) + sum(w["cost"] for w in workers), 4),
        "llm_calls_note": "기획 2번 + 워커마다 에이전트 1번(내부 여러 턴) + 종합 1번",
        "events": list(PROGRESS.get(run_id, [])),
    }
    return rec


if __name__ == "__main__":
    q = " ".join(sys.argv[1:]) or "전기분해로 침출수의 암모니아성 질소를 줄이는 특허의 운전 조건과 제거율"
    r = run_team(q)
    print(json.dumps({k: r[k] for k in ("seconds", "tool_calls", "tokens", "cost")}, ensure_ascii=False))
    print(r["final"]["summary"][:2000])
