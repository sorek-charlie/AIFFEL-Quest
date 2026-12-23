"""인터넷·키 없이 배선을 시험한다:  python tests/test_offline.py"""
import os
import sys
from pathlib import Path

os.environ["LLM_PROVIDER"] = "fake"
os.environ.setdefault("ROUTER_TODAY", "2026-12-23")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from datetime import date  # noqa: E402

import agent  # noqa: E402
from core import config, memory, rules  # noqa: E402

T = date(2026, 12, 23)


def test_rules():
    assert rules.mask("김부장님 010-1234-5678")[0] == "[이름]부장님 [전화]"
    assert rules.mask("2026-12-23 회의")[0] == "2026-12-23 회의"  # 날짜는 계좌로 가리지 않음
    assert rules.mask("오늘 오후 4시 반 이사님 보고")[0] == "오늘 오후 4시 반 이사님 보고"  # '반'은 이름이 아님
    assert rules.mask("거래처 사장님 저녁 접대")[0] == "거래처 사장님 저녁 접대"
    assert rules.mask("김철수 부장님, 박과장님")[0] == "[이름] 부장님, [이름]과장님"
    assert rules.mask("공용 주차장 이용료")[0] == "공용 주차장 이용료" and rules.mask("주차장님")[0] == "[이름]차장님"
    assert rules.amount_of("3만5천원") == 35000 and rules.amount_of("84,000원") == 84000 and rules.amount_of("380만 원") == 3800000
    assert rules.parse_date("다음 주 화요일", T) == date(2026, 12, 29)
    assert rules.parse_date("12/30", T) == date(2026, 12, 30) and rules.parse_date("1월 7일", T) == date(2027, 1, 7)
    assert rules.parse_time("저녁 7시") == "19:00" and rules.parse_time("2시반") == "14:30" and rules.parse_time("오전10시") == "10:00"
    assert rules.rule_route("1월 7일 10시 UV 설비 업체 미팅 일정 등록해줘", "v1")[0] == "설비 기술"
    assert rules.rule_route("1월 7일 10시 UV 설비 업체 미팅 일정 등록해줘", "v2")[0] is None
    assert rules.rule_route("펌프 수리비 45만원 이체함", "v2")[0] == "설비 기술"
    assert rules.rule_route("펌프 수리비 45만원 이체함", "v3")[0] is None


def test_graph():
    s = agent.run("RO 약품 세정하다가 약품 유출된 것 같아요")
    assert s["handoff"] and "위험" in s["reason"] and s["trace"][-1]["step"] == "확인 필요 목록"
    s = agent.run("막 교체비 380만원 법카로 결제했습니다")
    assert s["category"] == "지출" and s["handoff"] and "초과" in s["reason"]
    s = agent.run("RO 차압이 기준보다 20% 높게 나와요")
    out = agent.to_api(s, 1)
    assert out["result"]["kind"] == "equip" and out["result"]["evidence"]["file"].startswith("docs/manual/RO.md")
    for k in ("category", "confidence", "handoff", "reason", "trace", "masked", "cost"):
        assert k in out


def test_other_program():
    from core.handlers import _other_program
    smart, voucher = {"doc": "2027 스마트공장 구축 지원사업 공고"}, {"doc": "2027 경기도 수출 바우처 공고"}
    assert _other_program("청년 일자리 지원사업", smart) and _other_program("R&D 지원사업", smart) and _other_program("스마트공장", voucher)
    assert not _other_program("경기도 스마트공장 지원사업", smart) and not _other_program("바우처", voucher) and not _other_program("", smart)


def test_memory():
    recs = memory.records()
    assert len(recs) == 100 and len({r["masked"] for r in recs}) == 100
    assert {c: sum(r["category"] == c for r in recs) for c in config.LABELS} == dict.fromkeys(config.LABELS, 20)
    assert all(memory.evidence_ok(r) for r in recs)  # 근거 문서를 고쳤으면 tools/build_history.py를 다시 돌린다
    s = agent.run("수질개선 지원사업 마감 언제야")  # 저장된 문장과 같음(문장부호만 다름)
    assert s["source"] == "memory" and not s["handoff"] and s["result"]["kind"] == "guide"
    assert agent.run("수질개선 지원사업 마감 언제야", {"memory": False})["source"] == "rule"  # 채점할 때는 끈다
    assert memory.targets("수출 바우처 마감") != memory.targets("스마트공장 마감")
    for r in recs:  # 똑같이 물으면 LLM 없이 똑같은 답 (날짜가 달라진 일정 · 지출은 다시 처리)
        if memory.date_ok(r, r["masked"]):
            s = agent.run(r["masked"])
            res = {k: v for k, v in s["result"].items() if k != "from_record"}
            assert res == r["result"] and s["category"] == r["category"] and not s["costs"], r["masked"]
    assert memory.norm("1.5만원") != memory.norm("15만원") and memory.norm("48,000원 결제.") == memory.norm("48000원결제")
    s = agent.run("그거 처리해 줘. 연기 나")
    assert s["handoff"] and "위험" in s["reason"]


if __name__ == "__main__":
    test_rules()
    test_graph()
    test_other_program()
    test_memory()
    print("오프라인 시험 통과")
