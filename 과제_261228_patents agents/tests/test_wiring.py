"""실제 LLM 없이, 정해 둔 대답을 내는 가짜 모델로 create_agent·ToolCallLimitMiddleware·구조화 출력 연결을 시험한다.

  python -m pytest -q tests
"""
import itertools
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["MOCK_LLM"] = "0"

from langchain_core.language_models.chat_models import BaseChatModel  # noqa: E402
from langchain_core.messages import AIMessage  # noqa: E402
from langchain_core.outputs import ChatGeneration, ChatResult  # noqa: E402
from langchain_core.runnables import RunnableLambda  # noqa: E402

import agents  # noqa: E402
import config  # noqa: E402

_ids = itertools.count()


def call(name, args):
    return {"name": name, "args": args, "id": f"c{next(_ids)}", "type": "tool_call"}


class Scripted(BaseChatModel):
    script: list = []
    structured: dict = {}
    seen: list = []

    @property
    def _llm_type(self):
        return "scripted"

    def bind_tools(self, tools, **kw):
        return self

    def with_structured_output(self, schema, **kw):
        return RunnableLambda(lambda _x, **k: self.structured[schema.__name__])

    def _generate(self, messages, stop=None, run_manager=None, **kw):
        self.seen.append(messages)
        msg = self.script.pop(0)
        msg.usage_metadata = {"input_tokens": 100, "output_tokens": 10, "total_tokens": 110}
        msg.response_metadata = {"model_name": "gpt-5.6-luna"}
        return ChatResult(generations=[ChatGeneration(message=msg)])


def row(pid, ev):
    return {"patent_id": pid, "relevant": True, "method": "m", "process": "p", "conditions": [{"name": "전류밀도", "value": "20", "unit": "mA/㎠"}],
            "targets": [], "evidence": ev, "evidence_section": "claims", "missing": []}


def test_worker_limit_and_structured(monkeypatch):
    from corpus import get_corpus
    cp = get_corpus()
    pid = "KR101324274B1"
    ev = cp.by_id[pid]["claims"][10:90]
    reads = [AIMessage(content="", tool_calls=[call("read_patents", {"patent_ids": [pid], "section": "claims"})]) for _ in range(config.WORKER_READ_LIMIT + 2)]
    final = AIMessage(content="", tool_calls=[call("WorkerOut", {"rows": [row(pid, ev)], "note": "ok"})])
    m = Scripted(script=reads + [final])
    monkeypatch.setattr(config, "chat", lambda name: m)
    task = {"tid": "T1", "title": "t", "instruction": "i", "patent_ids": [pid]}
    res = agents.run_worker("질문", task, [], 1)
    assert res["error"] is None, res["error"]
    assert res["read_calls"] == config.WORKER_READ_LIMIT          # 상한을 넘은 호출은 코드가 막았다
    assert res["rows"][0]["patent_id"] == pid
    assert res["usage"]["in"] > 0
    from checks import review_attempt
    v = review_attempt(res)
    assert v["quote_fail"] == 0 and not v["redo"]


def test_single_two_limits(monkeypatch):
    pid = "KR101324274B1"
    seq = [AIMessage(content="", tool_calls=[call("search_patents", {"query": "가축 매몰지"})]) for _ in range(3)]
    seq += [AIMessage(content="", tool_calls=[call("read_patents", {"patent_ids": [pid], "section": "claims"})]) for _ in range(3)]
    seq += [AIMessage(content="", tool_calls=[call("SingleOut", {"rows": [row(pid, "x")], "summary": "답"})])]
    m = Scripted(script=seq)
    monkeypatch.setattr(config, "chat", lambda name: m)
    res = agents.run_single("질문", search_budget=2, read_budget=2)
    assert res["error"] is None, res["error"]
    assert res["search_calls"] == 2 and res["read_calls"] == 2
    assert res["summary"] == "답"


def test_plan_caps(monkeypatch):
    from agents import Plan, Queries, Task
    cand_q = Queries(queries=["침출수 전기분해", "KR101324274B1"])
    m = Scripted(structured={"Queries": cand_q})
    monkeypatch.setattr(config, "chat", lambda name: m)
    from corpus import get_corpus
    ids = [pid for pid, _ in get_corpus().search("침출수 전기분해", 40)]
    m.structured["Plan"] = Plan(tasks=[Task(title="큰 묶음", instruction="i", patent_ids=ids[:25] + ["KR0000000A"]),
                                       Task(title="겹침", instruction="i", patent_ids=ids[:3])], skipped=[], reason="r")
    p = agents.coordinator_plan("침출수 전기분해 KR101324274B1")
    assert "KR101324274B1" == p["candidates"][0] or "KR101324274B1" in p["candidates"]
    sizes = [len(t["patent_ids"]) for t in p["tasks"]]
    assert all(s <= config.MAX_PATENTS_PER_TASK for s in sizes) and len(p["tasks"]) <= config.MAX_TASKS
    allids = [x for t in p["tasks"] for x in t["patent_ids"]]
    assert len(allids) == len(set(allids)) and "KR0000000A" not in allids
