"""LLM 없이(견본 모드) 구조가 코드대로 지켜지는지 본다:  python -m pytest -q"""
import importlib
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("MOCK_LLM", "1")
    monkeypatch.setenv("CHECKPOINT_DB", str(tmp_path / "cp.sqlite"))
    monkeypatch.setenv("OUTBOX", str(tmp_path / "outbox.jsonl"))
    monkeypatch.setenv("GATE_PRESET", "P5")
    for m in ["config", "catalog", "gate", "planner", "issuer", "agent"]:
        if m in sys.modules:
            importlib.reload(sys.modules[m])
    import agent
    import planner
    calls = {"n": 0}
    real = planner.make_plan

    def counting(*a, **k):
        calls["n"] += 1
        return real(*a, **k)
    monkeypatch.setattr(agent, "make_plan", counting)
    return agent, calls, tmp_path


def req(text, subjects, memo=""):
    from catalog import parse_subjects
    return {"purpose_text": text, "memo": memo, "requester": "테스트", "subjects": parse_subjects(subjects)}


LOAN = req("법인 운전자금 대출 신청이라 서류 일체", "S1|법인|고객 회사|(주)가나;S2|개인|고객 회사 대표|대표 김○○")
SOLE = req("개인사업자 대출 서류 준비해 주세요", "S1|개인사업자|고객 회사|가나상회;S2|개인|고객 본인|대표 이○○")
CAR = req("판매자 차량 등록원부 떼 주세요", "S1|차량|거래 상대 소유|12가 3456")


def outbox(tmp):
    p = tmp / "outbox.jsonl"
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


def test_auto_path_sends_once(env):
    agent, calls, tmp = env
    a = agent.Agent()
    tid = a.start(SOLE)
    v = a.snapshot(tid)
    assert v["status"] == "발급 요청 보냄" and not v["waiting"]
    assert len(outbox(tmp)) == 1 and calls["n"] == 1


def test_stop_then_approve_does_not_call_llm_again(env):
    agent, calls, tmp = env
    a = agent.Agent()
    tid = a.start(LOAN)
    v = a.snapshot(tid)
    assert v["waiting"] and v["next"] == ["review"] and "C1" in v["stop_reasons"]
    assert outbox(tmp) == [], "멈춘 동안에는 아무것도 나가지 않는다"
    p = v["payload"]
    assert p["effects"]["payment_won"] == 1400 and p["request"]["purpose_text"] and p["reasons"]
    a.resume(tid, {"action": "approve"})
    assert a.snapshot(tid)["status"] == "발급 요청 보냄"
    assert calls["n"] == 1, "이어 갈 때 LLM을 다시 부르지 않는다"
    with pytest.raises(ValueError):
        a.resume(tid, {"action": "approve"})
    assert len(outbox(tmp)) == 1


def test_issuer_is_idempotent(env):
    agent, calls, tmp = env
    import issuer
    issuer.send("T1", SOLE, [{"code": "S02", "subject": "S1"}], "승인")
    r = issuer.send("T1", SOLE, [{"code": "S02", "subject": "S1"}], "승인")
    assert r.get("duplicate_blocked") and len(outbox(tmp)) == 1


def test_rejudge_limit_goes_to_reject(env):
    agent, calls, tmp = env
    a = agent.Agent()
    tid = a.start(LOAN)
    for i in range(2):
        a.resume(tid, {"action": "rejudge", "instruction": f"지시{i}"})
        v = a.snapshot(tid)
        assert v["waiting"] and "R" in v["stop_reasons"] and v["rejudge"] == i + 1
    a.resume(tid, {"action": "rejudge", "instruction": "세 번째"})
    v = a.snapshot(tid)
    assert v["status"] == "반려" and calls["n"] == 3 and outbox(tmp) == []
    assert v["instructions"] == ["지시0", "지시1"]


def test_edit_removes_and_validates_additions(env):
    agent, calls, tmp = env
    a = agent.Agent()
    tid = a.start(LOAN)
    a.resume(tid, {"action": "edit", "remove": ["C01"], "add": [{"code": "T02", "subject": "S1"}, {"code": "ZZ9", "subject": "S1"}]})
    v = a.snapshot(tid)
    codes = [d["code"] for d in v["final_docs"]]
    assert "C01" not in codes and "T02" in codes and "ZZ9" not in codes
    assert outbox(tmp)[0]["payment_won"] == 0


def test_reject_sends_nothing(env):
    agent, calls, tmp = env
    a = agent.Agent()
    tid = a.start(CAR)
    assert "C2" in a.snapshot(tid)["stop_reasons"]
    a.resume(tid, {"action": "reject", "note": "위임 확인 전"})
    assert a.snapshot(tid)["status"] == "반려" and outbox(tmp) == []


def test_pending_survives_restart(env):
    agent, calls, tmp = env
    a = agent.Agent()
    tid = a.start(LOAN)
    a.close()
    b = agent.Agent()   # 프로그램을 다시 켠 것과 같다 (같은 체크포인터 파일)
    assert tid in [x["thread_id"] for x in b.listing() if x["waiting"]]
    b.resume(tid, {"action": "approve"})
    assert b.snapshot(tid)["status"] == "발급 요청 보냄" and calls["n"] == 1


def test_gate_criteria(env):
    from gate import check
    base = req("x", "S1|법인|고객 회사|가;S2|개인|고객 가족|배우자;S3|차량|고객 소유|차")
    plan = {"purposes": ["custom"], "confident": False, "unsure_reason": "모호", "not_in_catalog": ["졸업증명서"],
            "docs": [{"code": "C13", "subject": "S1"}, {"code": "P07", "subject": "S2"}, {"code": "P03", "subject": "S2"},
                     {"code": "V01", "subject": "S1"}]}
    h = check(plan, base)
    assert {"C1", "C2", "C2i", "C3", "C4", "C5"} <= set(h)
    assert "금액 미정" in h["C1"] and "배우자" in h["C2"] and "V01" in h["C3"]
    ok = {"purposes": ["loan_corp"], "confident": True, "docs": [{"code": "S02", "subject": "S1"}]}
    assert check(ok, req("x", "S1|법인|고객 회사|가")) == {}
