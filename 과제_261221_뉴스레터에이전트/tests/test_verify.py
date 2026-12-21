"""검수 로직 단위 테스트 — 일부러 틀린 요약을 넣어 실제로 걸러 내는지 확인한다."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import newsletter as nl  # noqa: E402

EVIDENCE = ("[제목] 웹케시, AI 경리 에이전트 '경리365' 첫선\n"
            "웹케시가 AI 경리 에이전트 '경리365'를 공개했다. 정식 출시는 2월이며 중소기업 3만 곳을 목표로 한다.")
GOOD = {"headline": "웹케시, AI 경리 에이전트 공개", "summary": "웹케시가 '경리365'를 공개했고 2월에 정식 출시한다.",
        "insight": "중소기업용 업무 에이전트 수요를 보여 준다.", "action": "에이전트 서비스 기획 사례로 정리해 보자.",
        "evidence_quotes": ["웹케시가 AI 경리 에이전트 '경리365'를 공개했다."]}


def test_good_summary_passes():
    assert nl.code_checks(GOOD, EVIDENCE) == []


def test_injected_number_is_caught():
    bad = nl.inject_fault(GOOD)
    issues = nl.code_checks(bad, EVIDENCE)
    assert any("1,250" in x for x in issues)


def test_wrong_number_is_caught():
    bad = dict(GOOD, summary="웹케시가 '경리365'를 공개했고 중소기업 5만 곳을 목표로 한다.")
    assert any("5만" in x for x in nl.code_checks(bad, EVIDENCE))


def test_fabricated_quote_is_caught():
    bad = dict(GOOD, evidence_quotes=["웹케시는 업계 최초로 완전 자동 경리를 구현했다."])
    assert any("[근거]" in x for x in nl.code_checks(bad, EVIDENCE))


def test_empty_field_is_caught():
    bad = dict(GOOD, insight="")
    assert any("insight" in x for x in nl.code_checks(bad, EVIDENCE))


def test_rules_backend_runs_without_llm():
    llm = nl.LLM("rules", "rules")
    it = nl.Item(id="t", source="zdnet", source_name="ZDNet Korea", title="웹케시, AI 경리 에이전트 공개",
                 url="https://example.com", rss_summary=EVIDENCE, published="")
    assert nl.rule_judge(it)["relevance"] >= 1
    s = nl.summarize(it, {"type": "RSS 요약", "text": EVIDENCE, "fulltext_note": ""}, llm)
    assert nl.code_checks(s, EVIDENCE) == []
