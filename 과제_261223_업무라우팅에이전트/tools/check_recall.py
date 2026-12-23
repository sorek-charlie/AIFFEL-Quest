"""비슷한 문장은 저장된 답을 쓰고, 대상이 다른 문장은 쓰지 않는지 실제 모델로 확인한다:  python tools/check_recall.py"""
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agent  # noqa: E402

# (문장, 기대: 저장된 기록의 앞부분 / "처리" = 새 값으로 처리 / "넘김" / "안씀" = 저장된 답을 쓰지 않음)
CASES = [
    ("스마트공장 사업 언제 마감돼요?", "경기도 스마트공장 지원사업 마감"), ("스마트공장 신청할 때 뭐 내야 하나요", "스마트공장 지원사업 제출"),
    ("수출바우처 최대 금액 알려줘", "수출 바우처 지원 한도"), ("수질 개선 사업 신청 언제까지야?", "수질개선"),
    ("중소벤처기업진흥공단 1월 대출 접수 마감 알려줘", "중진공"), ("바우처는 언제까지 신청해요?", "수출 바우처 신청 마감"),
    ("스마트공장 사업 우리 회사가 얼마나 부담해?", "스마트공장 지원사업 기업 부담"), ("바우처 자부담 비율 알려줘", "수출 바우처 기업 부담"),
    ("UV 센서 수치가 기준보다 낮은데 뭐 먼저 확인해?", "UV 강도"), ("전기분해 전류는 떨어지고 전압은 올라가요", "전기분해 전압"),
    ("펌프 유량이 줄어든 것 같은데 어떻게 점검해?", "펌프 유량"), ("UV 램프 교체 시기가 궁금해", "UV 램프는 언제"),
    ("법카를 분실했어요", "법인카드 잃어"), ("휴가 신청 어떻게 해?", "연차"), ("넌 무슨 일을 해 줄 수 있니", "이 프로그램"),
    ("월급 명세서 받고 싶어요", "급여명세서"), ("RO 카트리지 필터 점검 시점은?", "RO 전처리"), ("전극에 스케일 생겼는데 어떡해?", "전기분해 전극에"),
    ("와이파이 비번 뭐예요", "사무실 와이파이"), ("다음 주 목요일 오후 1시 김포 현장 미팅 잡아줘", "처리"),
    ("선반 7만원에 구매했다. 처리해 줘", "처리"), ("어제 주유비 8만원 법카로 결제했어", "처리"),
    ("노트북 200만원에 구매했다. 처리해?", "넘김"), ("펌프 쪽에 누수가 보여요. 유량도 줄었어", "넘김"),
    *[("청년 일자리 지원사업 마감 언제야?", "넘김")] * 4, *[("R&D 지원사업 지원 한도 얼마야?", "넘김")] * 4,
    ("스마트공장 접수 시작은 언제야?", "안씀"), ("스마트공장 선정 결과 발표는 언제야?", "안씀"), ("UV 램프 가격 얼마야?", "안씀"), ("수출 바우처 우편 접수 되나요?", "안씀"), ("수출 바우처 제출 서류 알려줘", "안씀"),
    ("UV 전압이 올랐어", "안씀"), ("UV 막 차압이 올랐어", "안씀"), ("영화 추천해 줘", "안씀"),
    ("RO 차압 올랐어. 그리고 내일 3시 회의도 잡아줘", "안씀"),
]


def one(c):
    s = agent.run(c[0])
    used = (s.get("result") or {}).get("from_record", "")
    want = c[1]
    ok = {"처리": not s["handoff"] and not used, "넘김": s["handoff"], "안씀": not used}.get(want, bool(used) and used.startswith(want))
    return ok, c, s, used


if __name__ == "__main__":
    with ThreadPoolExecutor(max_workers=6) as ex:
        out = list(ex.map(one, CASES))
    for ok, (text, want), s, used in out:
        print("OK" if ok else "NG", "|", text, "| 기대", want, "|", s["category"], s["source"], s["confidence"], "| 넘김:" + s["reason"] if s["handoff"] else "| 답", "|", used, "|", s["total_ms"], "ms")
    good = sum(o[0] for o in out)
    print(f"{good}/{len(out)} 통과")
    sys.exit(good != len(out))
