"""도구, 구조화 출력 형식, 프롬프트, 그리고 코디네이터·워커·단일 에이전트를 부르는 함수.

MOCK_LLM=1 이면 LLM 대신 규칙으로 같은 형식의 결과를 만든다(그래프 구조와 코드 상한을 시험할 때만 쓴다).
"""
import re
import threading
import time
from typing import Literal

from pydantic import BaseModel, Field

import config as C
from corpus import SECTIONS, get_corpus

# ── 진행 기록 (데모 화면이 0.7초마다 읽어 간다) ─────────────────────
PROGRESS: dict[str, list] = {}
_lock = threading.Lock()


def log(run_id: str, **ev):
    if not run_id:
        return
    with _lock:
        PROGRESS.setdefault(run_id, []).append({"t": round(time.time(), 3), **ev})


# ── 구조화 출력 형식 ─────────────────────────────────────────────
class Queries(BaseModel):
    queries: list[str] = Field(description="특허 검색어 2~4개. 처리 방식이나 대상 물질이 서로 다르게")


class Task(BaseModel):
    title: str = Field(description="과제 이름 (예: 전해 산화 – 전극·전류밀도)")
    instruction: str = Field(description="워커에게 주는 지시: 이 묶음에서 무엇을 표에 채울지")
    patent_ids: list[str] = Field(description="이 워커가 읽을 특허 번호")


class Plan(BaseModel):
    tasks: list[Task]
    skipped: list[str] = Field(description="질문과 관계없어 뺀 후보 특허 번호")
    reason: str = Field(description="이렇게 나눈 기준 한두 문장")


class Cond(BaseModel):
    name: str = Field(description="항목 (예: 전압, 전류밀도, 체류시간, pH, 유량, 측정 항목, 제어 대상)")
    value: str = Field(description="원문에 적힌 값 그대로 (예: 5~10, 20). 숫자가 없으면 짧은 말")
    unit: str = Field(description="단위 (예: V, mA/㎠, 분, mg/L). 없으면 빈 문자열")


class Target(BaseModel):
    substance: str = Field(description="대상 물질 (예: COD, 암모니아성 질소, 색도)")
    result: str = Field(description="원문에 적힌 제거율이나 처리 결과")


class Row(BaseModel):
    patent_id: str
    relevant: bool = Field(description="질문과 관계있으면 true")
    method: str = Field(description="처리 방식 한 줄")
    process: str = Field(description="공정 순서나 구성 (예: 응집 → 전해조 → RO)")
    conditions: list[Cond]
    targets: list[Target]
    evidence: str = Field(description="도구가 보여 준 원문 문장 일부를 한 글자도 바꾸지 않고 40~120자")
    evidence_section: str = Field(description="evidence를 읽은 부분 (claims, conditions, effects 등)")
    missing: list[str] = Field(description="찾지 못한 항목")


class WorkerOut(BaseModel):
    rows: list[Row]
    note: str = Field(description="이 묶음에서 눈에 띈 점이나 못 찾은 점 한두 문장")


class SingleOut(BaseModel):
    rows: list[Row]
    summary: str = Field(description="질문에 대한 답. 표에 있는 숫자만 쓴다")


# ── 프롬프트 ──────────────────────────────────────────────────────
ROW_RULES = """표 채우기 규칙
- 특허마다 한 행. 값은 원문에 적힌 숫자와 단위를 그대로 옮기고, 원문에 없는 값은 지어내지 말고 missing에 적는다.
- evidence에는 도구가 보여 준 원문 문장의 일부를 한 글자도 바꾸지 않고 40~120자로 옮긴다. 요약하거나 고쳐 쓰지 않는다.
- 질문과 관계없는 특허는 relevant=false로 두고 method만 짧게 적는다."""

QUERY_SYS = """너는 침출수 처리 특허 1,000건을 여러 워커에게 나눠 읽게 하는 코디네이터다.
질문에 답할 특허를 찾도록 검색어를 2~4개 만든다. 처리 방식·대상 물질·장치가 서로 다른 쪽을 덮도록 하고,
질문에 특허 번호가 있으면 그 번호를 검색어 하나로 그대로 넣는다."""

PLAN_SYS = f"""너는 침출수 처리 특허를 여러 워커에게 나눠 읽게 하는 코디네이터다.
질문과 검색으로 찾은 후보 특허 목록을 보고, 질문에 답하는 데 필요한 특허만 골라 처리 방식이 비슷한 것끼리 묶어 워커 과제를 만든다.
- 과제는 1~{C.MAX_TASKS}개, 과제 하나에 특허 {C.MAX_PATENTS_PER_TASK}건 이하, 한 특허는 한 과제에만 넣는다.
- 질문과 관계없는 후보는 빼고 skipped에 적는다. 관련 특허가 한두 건뿐이면 과제 하나로 충분하다.
- instruction에는 그 묶음에서 표에 채울 것(처리 방식, 공정 순서, 운전 조건 값과 단위, 대상 물질과 제거율 등)을 질문에 맞게 구체적으로 적는다."""

WORKER_SYS = f"""너는 침출수 특허를 읽어 표를 채우는 워커다. 맡은 특허만 read_patents 도구로 읽는다.
- read_patents는 {{limit}}번까지 쓸 수 있고, 한 번에 특허 {C.READ_BATCH}건의 같은 부분을 읽는다.
- 보통 conditions(운전 조건 숫자 문장)와 claims(청구항)를 먼저 읽고, 모자라면 effects·embodiment·solution을 읽는다.
- 다른 워커가 맡은 범위는 읽지 않는다: {{others}}
{ROW_RULES}"""

SINGLE_SYS = f"""너는 혼자서 침출수 특허 1,000건을 다루는 에이전트다.
search_patents로 질문에 맞는 특허를 찾고 read_patents로 읽어 특허마다 한 행을 채운 뒤, summary에 질문에 대한 답을 쓴다.
- search_patents는 {{s}}번, read_patents는 {{r}}번까지 쓸 수 있다. read_patents는 한 번에 특허 {C.READ_BATCH}건의 같은 부분을 읽는다.
- summary는 첫 줄에 한 문장 답, 이어서 기술 묶음별 핵심, 시뮬레이터에 넣을 운전 조건 후보, 근거가 부족한 점 순서로 쓰고, 표에 있는 숫자만 쓴다.
{ROW_RULES}"""

SYNTH_SYS = """너는 워커들이 채운 특허 표를 받아 질문에 답하는 코디네이터다. 아래 표와 범위만 근거로 쓰고, 표에 없는 숫자는 쓰지 않는다.
형식:
첫 줄: 질문에 대한 한 문장 답
## 기술 묶음 — 묶음마다 2~3줄, 대표 특허 번호를 괄호로
## 시뮬레이터 운전 조건 후보 — 범위 표에 있는 값만
## 빈 곳 — 근거가 부족하거나 원문에서 찾지 못한 점"""


# ── 도구 ──────────────────────────────────────────────────────────
def make_tools(counter: dict, allowed: set | None = None, run_id="", who=""):
    """counter: {'search': n, 'read': n, 'read_ids': set} 를 도구가 직접 센다."""
    from langchain_core.tools import tool
    cp = get_corpus()
    Section = Literal["conditions", "claims", "effects", "solution", "embodiment", "drawings", "field", "problem", "abstract"]

    @tool
    def read_patents(patent_ids: list[str], section: Section = "conditions") -> str:
        """특허 번호 최대 4개의 같은 부분을 읽는다. section: conditions(운전 조건 숫자 문장), claims(청구항), effects, solution, embodiment(실시예), drawings(도면 설명), field, problem, abstract."""
        counter["read"] = counter.get("read", 0) + 1
        ids = [p.strip() for p in patent_ids][: C.READ_BATCH]
        log(run_id, kind="tool", who=who, tool="read_patents", section=section, ids=ids)
        out = []
        for pid in ids:
            if allowed is not None and pid not in allowed:
                out.append(f"### {pid}\n(맡지 않은 특허라 읽지 않았다)")
                continue
            if pid not in cp.by_id:
                out.append(f"### {pid}\n(없는 특허 번호)")
                continue
            counter.setdefault("read_ids", set()).add(pid)
            out.append(f"### {pid} | {cp.by_id[pid]['title']}\n[{SECTIONS.get(section, section)}]\n{cp.section(pid, section)}")
        return "\n\n".join(out)

    @tool
    def search_patents(query: str) -> str:
        """침출수 특허 1,000건에서 검색어와 가까운 특허 15건의 번호, 제목, IPC, 요약 앞부분을 돌려준다. 특허 번호를 넣으면 그 특허가 먼저 나온다."""
        counter["search"] = counter.get("search", 0) + 1
        log(run_id, kind="tool", who=who, tool="search_patents", query=query)
        return "\n".join(cp.line(pid) for pid in search_ids(query, C.SEARCH_K))

    return read_patents, search_patents


def search_ids(query: str, k: int) -> list[str]:
    cp = get_corpus()
    exact = [m for m in re.findall(r"KR\d{6,}[A-Z]\d?", query.upper()) if m in cp.by_id]
    rest = [pid for pid, _ in cp.search(query, k + len(exact)) if pid not in exact]
    return (exact + rest)[:k]


def _usage(handler) -> dict:
    tin = tout = 0
    by = {}
    for model, u in (handler.usage_metadata if handler else {}).items():
        a, b = u.get("input_tokens", 0), u.get("output_tokens", 0)
        tin += a; tout += b
        by[model] = {"in": a, "out": b}
    return {"in": tin, "out": tout, "by_model": by}


def _handler():
    from langchain_core.callbacks import UsageMetadataCallbackHandler
    return UsageMetadataCallbackHandler()


def _cost(usage: dict) -> float:
    total = 0.0
    for model, u in usage.get("by_model", {}).items():
        key = next((k for k in C.PRICE if model.startswith(k)), model)
        total += C.cost(key, u["in"], u["out"])
    return round(total, 4)


# ── 코디네이터: 검색어 → 후보 → 과제 ───────────────────────────────
def coordinator_plan(question: str, run_id="") -> dict:
    t0 = time.time()
    counter = {"search": 0}
    if C.MOCK:
        queries = _mock_queries(question)
        u = {"in": 0, "out": 0, "by_model": {}}
    else:
        h = _handler()
        queries = C.chat(C.BIG_MODEL).with_structured_output(Queries).with_retry(stop_after_attempt=2).invoke(
            [("system", QUERY_SYS), ("user", question)], config={"callbacks": [h]}).queries[:4]
    cp = get_corpus()
    cand: list[str] = []
    per = max(10, C.CANDIDATES // max(1, len(queries)))
    for q in queries:
        counter["search"] += 1
        log(run_id, kind="tool", who="coordinator", tool="search_patents", query=q)
        for pid in search_ids(q, per):
            if pid not in cand:
                cand.append(pid)
    for pid in search_ids(question, C.CANDIDATES):
        if len(cand) >= C.CANDIDATES:
            break
        if pid not in cand:
            cand.append(pid)
    cand = cand[: C.CANDIDATES]
    listing = "\n".join(cp.line(pid, 110) for pid in cand)
    if C.MOCK:
        plan = _mock_plan(question, cand)
    else:
        plan = C.chat(C.BIG_MODEL).with_structured_output(Plan).with_retry(stop_after_attempt=2).invoke(
            [("system", PLAN_SYS), ("user", f"질문: {question}\n\n후보 특허 {len(cand)}건\n{listing}")],
            config={"callbacks": [h]})
        u = _usage(h)
    tasks = enforce_caps(plan, cand)
    return {"queries": queries, "candidates": cand, "tasks": tasks, "skipped": list(plan.skipped)[:80],
            "reason": plan.reason, "search_calls": counter["search"], "usage": u, "cost": _cost(u),
            "seconds": round(time.time() - t0, 2)}


def enforce_caps(plan: Plan, cand: list[str]) -> list[dict]:
    """코드가 지키는 상한: 후보 밖 번호 제거, 중복 제거, 과제당 특허 수, 과제 수."""
    seen, tasks, cap = set(), [], C.MAX_PATENTS_PER_TASK
    for t in plan.tasks:
        ids = [p for p in dict.fromkeys(x.strip().upper() for x in t.patent_ids) if p in cand and p not in seen]
        chunks = [ids[i:i + cap] for i in range(0, len(ids), cap)]
        for j, chunk in enumerate(chunks):
            if len(tasks) >= C.MAX_TASKS:
                break
            seen.update(chunk)
            title = t.title + (f" ({j + 1})" if len(chunks) > 1 else "")
            tasks.append({"tid": f"T{len(tasks) + 1}", "title": title, "instruction": t.instruction, "patent_ids": chunk})
    return tasks


# ── 워커 ──────────────────────────────────────────────────────────
def run_worker(question: str, task: dict, others: list[str], attempt: int, feedback: str = "", run_id="") -> dict:
    who = f"{task['tid']}#{attempt}"
    start = time.time()
    log(run_id, kind="start", who=who, title=task["title"])
    counter = {"read": 0, "read_ids": set()}
    allowed = set(task["patent_ids"])
    cp = get_corpus()
    msg = (f"질문: {question}\n과제: {task['title']}\n지시: {task['instruction']}\n맡은 특허 {len(task['patent_ids'])}건:\n"
           + "\n".join(f"- {pid} | {cp.by_id[pid]['title']}" for pid in task["patent_ids"]))
    if feedback:
        msg += "\n\n[다시 맡긴 이유]\n" + feedback
    err = None
    u = {"in": 0, "out": 0, "by_model": {}}
    try:
        if C.MOCK:
            out = _mock_worker(task, counter, attempt, run_id, who)
        else:
            from langchain.agents import create_agent
            from langchain.agents.middleware import ToolCallLimitMiddleware
            from langchain.agents.structured_output import ToolStrategy
            read, _ = make_tools(counter, allowed, run_id, who)
            agent = create_agent(
                C.chat(C.SMALL_MODEL), [read],
                system_prompt=WORKER_SYS.format(limit=C.WORKER_READ_LIMIT, others="; ".join(others) or "없음"),
                middleware=[ToolCallLimitMiddleware(tool_name="read_patents", run_limit=C.WORKER_READ_LIMIT)],
                response_format=ToolStrategy(WorkerOut))
            h = _handler()
            res = agent.invoke({"messages": [("user", msg)]}, config={"callbacks": [h], "recursion_limit": 40})
            out = res.get("structured_response")
            u = _usage(h)
            if out is None:
                raise RuntimeError("워커가 표를 돌려주지 않았다")
        rows = [r.model_dump() for r in out.rows]
        note = out.note
    except Exception as e:  # 한 워커가 실패해도 나머지 결과는 그대로 쓴다. 점검 단계가 한 번 더 맡긴다.
        err, rows, note = C.safe_error(e), [], ""
    end = time.time()
    log(run_id, kind="end", who=who, rows=len(rows), error=err)
    return {"tid": task["tid"], "title": task["title"], "attempt": attempt, "instruction": task["instruction"],
            "patent_ids": task["patent_ids"], "feedback": feedback, "rows": rows, "note": note, "error": err,
            "read_calls": counter.get("read", 0), "read_ids": sorted(counter.get("read_ids", set())),
            "usage": u, "cost": _cost(u), "start": start, "end": end}


# ── 종합 요약 (숫자는 코드가 대조한다) ──────────────────────────────
def coordinator_summary(question: str, table_text: str, ranges_text: str) -> dict:
    if C.MOCK:
        return {"text": "(MOCK) " + question[:40] + "\n## 시뮬레이터 운전 조건 후보\n" + ranges_text[:600], "usage": {"in": 0, "out": 0, "by_model": {}}, "cost": 0}
    h = _handler()
    msg = C.chat(C.BIG_MODEL).invoke(
        [("system", SYNTH_SYS), ("user", f"질문: {question}\n\n[특허 표]\n{table_text}\n\n[운전 조건 범위 (코드 계산)]\n{ranges_text}")],
        config={"callbacks": [h]})
    text = msg.content if isinstance(msg.content, str) else "".join(
        b.get("text", "") for b in msg.content if isinstance(b, dict))
    u = _usage(h)
    return {"text": text.strip(), "usage": u, "cost": _cost(u)}


# ── 단일 에이전트 ─────────────────────────────────────────────────
def run_single(question: str, search_budget: int, read_budget: int, run_id="") -> dict:
    who = "single"
    start = time.time()
    log(run_id, kind="start", who=who, title="단일 에이전트")
    counter = {"search": 0, "read": 0, "read_ids": set()}
    err = None
    u = {"in": 0, "out": 0, "by_model": {}}
    try:
        if C.MOCK:
            out = _mock_single(question, counter, search_budget, read_budget, run_id)
        else:
            from langchain.agents import create_agent
            from langchain.agents.middleware import ToolCallLimitMiddleware
            from langchain.agents.structured_output import ToolStrategy
            read, search = make_tools(counter, None, run_id, who)
            agent = create_agent(
                C.chat(C.BASELINE_MODEL), [search, read],
                system_prompt=SINGLE_SYS.format(s=search_budget, r=read_budget),
                middleware=[ToolCallLimitMiddleware(tool_name="search_patents", run_limit=search_budget),
                            ToolCallLimitMiddleware(tool_name="read_patents", run_limit=read_budget)],
                response_format=ToolStrategy(SingleOut))
            h = _handler()
            res = agent.invoke({"messages": [("user", f"질문: {question}")]},
                               config={"callbacks": [h], "recursion_limit": 2 * (search_budget + read_budget) + 20})
            out = res.get("structured_response")
            u = _usage(h)
            if out is None:
                raise RuntimeError("단일 에이전트가 표를 돌려주지 않았다")
        rows, summary = [r.model_dump() for r in out.rows], out.summary
    except Exception as e:
        err, rows, summary = C.safe_error(e), [], ""
    end = time.time()
    log(run_id, kind="end", who=who, rows=len(rows), error=err)
    return {"rows": rows, "summary": summary, "error": err, "search_calls": counter.get("search", 0),
            "read_calls": counter.get("read", 0), "read_ids": sorted(counter.get("read_ids", set())),
            "usage": u, "cost": _cost(u), "start": start, "end": end}


# ── MOCK: LLM 없이 같은 형식을 흉내 낸다 ──────────────────────────
_GROUPS = [("전기·전해 산화", r"전기분해|전해|전기화학|전극"), ("오존·자외선·펜톤 산화", r"오존|자외선|UV|펜톤|광촉매|과산화"),
           ("막분리", r"역삼투|나노여과|MBR|분리막|막여과|멤브레인"), ("생물학적 처리", r"미생물|생물학적|활성슬러지|질산화|탈질|혐기"),
           ("감시·자동 제어", r"센서|자동\s?제어|PLC|원격|모니터링|감시|계측"), ("매립지 구조·차수", r"차수|집배수|복토|매립지")]


def _mock_queries(q):
    ids = re.findall(r"KR\d{6,}[A-Z]\d?", q.upper())
    return ids + [q] if ids else [q, q + " 운전 조건", q + " 장치"]


def _mock_plan(question, cand):
    cp = get_corpus()
    ids = re.findall(r"KR\d{6,}[A-Z]\d?", question.upper())
    if ids:
        return Plan(tasks=[Task(title="지정 특허 읽기", instruction="처리 단계와 구성 요소", patent_ids=ids[:1])], skipped=[], reason="특허 한 건")
    buckets = {}
    for pid in cand:
        d = cp.by_id[pid]
        for name, pat in _GROUPS:
            if re.search(pat, d["title"] + d["claims"][:1500]):
                buckets.setdefault(name, []).append(pid); break
    tasks = [Task(title=n, instruction=f"{n} 특허의 운전 조건과 제거율", patent_ids=v[: C.MAX_PATENTS_PER_TASK]) for n, v in buckets.items()]
    return Plan(tasks=tasks[: C.MAX_TASKS], skipped=[], reason="처리 방식 키워드로 묶음")


def _mock_row(pid, bad=False):
    cp = get_corpus(); d = cp.by_id[pid]
    sent = d["conditions"][0] if d["conditions"] else d["claims"][:100]
    conds = []
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(mA/㎠|V|분|시간|mg/[lL]|%|㎥/일)", sent):
        conds.append(Cond(name="값", value=m.group(1), unit=m.group(2)))
    ev = "가짜 근거 문장입니다 원문에 없는 문장" if bad else sent[:110]
    return Row(patent_id=pid, relevant=True, method=d["title"][:40], process="", conditions=conds[:3], targets=[],
               evidence=ev, evidence_section="conditions" if d["conditions"] else "claims", missing=[] if conds else ["운전 조건"])


def _mock_worker(task, counter, attempt, run_id, who):
    read, _ = make_tools(counter, set(task["patent_ids"]), run_id, who)
    ids = task["patent_ids"]
    for i in range(0, len(ids), C.READ_BATCH):
        if counter.get("read", 0) >= C.WORKER_READ_LIMIT:
            break
        read.invoke({"patent_ids": ids[i:i + C.READ_BATCH], "section": "conditions"})
        time.sleep(0.05)
    bad = attempt == 1 and task["tid"] == "T2"   # 점검 단계의 다시 맡기기를 시험하려고 일부러 틀린 근거를 낸다
    return WorkerOut(rows=[_mock_row(p, bad) for p in ids], note="mock")


def _mock_single(question, counter, s_budget, r_budget, run_id):
    read, search = make_tools(counter, None, run_id, "single")
    ids = []
    for q in _mock_queries(question)[:max(1, s_budget)]:
        search.invoke({"query": q})
        ids += [p for p in search_ids(q, C.SEARCH_K) if p not in ids]
    ids = ids[: r_budget * C.READ_BATCH]
    for i in range(0, len(ids), C.READ_BATCH):
        read.invoke({"patent_ids": ids[i:i + C.READ_BATCH], "section": "conditions"})
    return SingleOut(rows=[_mock_row(p) for p in ids], summary="(MOCK) 단일 에이전트 답")
