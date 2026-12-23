"""규칙 필터, 개인정보 가리기, 날짜·시간·금액 읽기.

라우팅 정규식은 설계 단계(web/app.js 견본)에서 평가셋을 만들기 전에 정한 것을 그대로 옮겼다.
날짜·금액 파서는 처리 결과를 코드로 검증할 때 쓴다.
"""
import re
from datetime import date, timedelta

from .config import DAY_NAMES, PRIORITY

# ── 개인정보 가리기 (LLM에는 가린 문장만 보낸다)
TITLES = "부장|과장|대리|차장|팀장|사장|대표|이사|실장|주임"
_MASKS = [
    (re.compile(r"\b\d{6}-?[1-4]\d{6}\b"), "[주민번호]"),
    (re.compile(r"01[016789]-?\d{3,4}-?\d{4}"), "[전화]"),
    (re.compile(r"\b\d{2,3}-\d{3,4}-\d{4}\b"), "[전화]"),
    (re.compile(r"\b(?!\d{4}-\d{1,2}-\d{1,2}\b)\d{3,6}-\d{2,6}-\d{2,7}\b"), "[계좌]"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "[이메일]"),
]
# 이름: 직함에 붙여 쓴 1~3글자(김부장님) 또는 한 칸 띄운 2~3글자(김철수 부장). '반 이사님', '거래처 사장님'은 이름이 아니다.
_NAME_ATTACHED = re.compile(rf"(?<![가-힣])[가-힣]{{1,3}}?(?=(?:{TITLES})(?:님)?)")
_NAME_SPACED = re.compile(rf"(?<![가-힣])[가-힣]{{2,3}}(?=\s(?:{TITLES})(?:님)?)")
NOT_NAMES = {"우리", "저희", "담당", "해당", "거래처", "고객사", "업체", "협력사", "본사", "지사", "현장", "공장", "신임", "전임",
             "후임", "새로운", "부서", "회사", "영업", "생산", "기술", "관리", "총무", "재무", "인사", "설비"}


def mask(text: str):
    n = 0
    out = text
    for rx, tag in _MASKS:
        out, k = rx.subn(tag, out)
        n += k
    for rx in (_NAME_ATTACHED, _NAME_SPACED):
        def name(m):
            nonlocal n
            if m.group(0) in NOT_NAMES or (m.group(0).endswith("주") and re.match(r"차장(?!님)", m.string[m.end():])):  # 주차장
                return m.group(0)
            n += 1
            return "[이름]"
        out = rx.sub(name, out)
    return out, n


# ── 라우팅 규칙 (설계 단계의 정규식)
RX = {
    "money": re.compile(r"(\d[\d,]*)\s*원|(\d+(?:\.\d+)?)\s*만\s*원"),
    "expense": re.compile(r"결제|법카|법인카드|카드|영수증|지출|구입|샀|점심|저녁|식대|주유|택시|비용"),
    "sched": re.compile(r"잡아|일정|미팅|회의|약속|방문|예약|만나"),
    "equip": re.compile(r"(?<![A-Za-z])RO(?![A-Za-z])|(?<![A-Za-z])UV(?![A-Za-z])|전기분해|차압|유량|유속|펌프|전극|역삼투|램프|침출수|전압|전류|막\s?오염", re.I),
    "grant": re.compile(r"지원\s?사업|공고|마감|보조금|바우처|자부담|신청\s?자격|스마트\s?공장"),
    "risk": re.compile(r"감전|누수|누출|화재|약품\s?유출|폭발|연기"),
}

_DATE_WORDS = re.compile(r"모레|내일|그제|그저께|어제|오늘|\d{1,2}\s*월\s*\d{1,2}\s*일|\d{1,2}/\d{1,2}|[월화수목금토일]요일")
_TIME = re.compile(r"(오전|오후|아침|저녁|밤)?\s*(\d{1,2})\s*시(\s*(\d{1,2})\s*분|\s*반)?")


def strong_weak(text: str, money_signal: bool = False):
    """범주마다 '확실한 신호(strong)'와 '단어만 걸린 신호(weak)'를 돌려준다.
    money_signal=True(v3)면 지출 단어가 없어도 금액이 있으면 지출 신호(weak)로 본다."""
    has_money = bool(RX["money"].search(text))
    has_when = bool(_DATE_WORDS.search(text) or _TIME.search(text))
    strong, weak = set(), set()
    if RX["equip"].search(text):
        strong.add("설비 기술")
    if RX["expense"].search(text):
        (strong if has_money else weak).add("지출")
    if RX["sched"].search(text):
        (strong if has_when else weak).add("일정")
    if RX["grant"].search(text):
        strong.add("지원사업")
    if money_signal and has_money and "지출" not in strong:
        weak.add("지출")
    order = lambda s: [c for c in PRIORITY if c in s]
    return order(strong), order(weak - strong)


def rule_route(text: str, version: str = "v2"):
    """규칙 라우터.
    v1: 확실한 신호가 하나라도 있으면 우선순위가 가장 높은 범주로 정한다.
    v2: 확실한 신호가 정확히 하나이고 다른 범주 단어가 섞이지 않았을 때만 정한다. 겹치면 LLM에 맡긴다.
    v3: v2 + 금액이 있으면 지출 단어가 없어도 지출 신호로 본다(조정용 E05 '펌프 수리비 45만원'을 읽고 추가).
    돌려주는 값: (범주 또는 None, 걸린 범주 목록, 메모)
    """
    strong, weak = strong_weak(text, money_signal=(version == "v3"))
    if not strong:
        return None, [], "확실한 패턴 없음"
    if version == "v1":
        return strong[0], strong, f"{' · '.join(strong)} 패턴"
    if len(strong) == 1 and not weak:
        return strong[0], strong, f"{strong[0]} 패턴"
    both = strong + weak
    return None, both, f"{' · '.join(both)} 신호가 겹침 — LLM에 맡김"


def risk_hit(text: str):
    m = RX["risk"].search(text)
    return m.group(0) if m else None


# ── 날짜·시간·금액 (검증용)
def _year_fit(today: date, m: int, d: int):
    try:
        c = date(today.year, m, d)
    except ValueError:
        return None
    if (c - today).days < -180:
        c = date(today.year + 1, m, d)
    elif (c - today).days > 185:
        c = date(today.year - 1, m, d)
    return c


def parse_date(text: str, today: date):
    if re.search(r"모레", text):
        return today + timedelta(days=2)
    if re.search(r"내일", text):
        return today + timedelta(days=1)
    if re.search(r"그제|그저께", text):
        return today - timedelta(days=2)
    if re.search(r"어제", text):
        return today - timedelta(days=1)
    if re.search(r"오늘", text):
        return today
    m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", text)
    if m:
        return date(int(m[1]), int(m[2]), int(m[3]))
    m = re.search(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일", text) or re.search(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?![\d/])", text)
    if m:
        return _year_fit(today, int(m[1]), int(m[2]))
    m = re.search(r"(다음\s*주\s*)?([월화수목금토일])요일", text)
    if m:
        idx = DAY_NAMES.index(m[2])
        if m[1]:  # 다음 주 월요일부터 센다
            monday = today + timedelta(days=7 - today.weekday())
            return monday + timedelta(days=idx)
        return today + timedelta(days=(idx - today.weekday()) % 7)
    return None


def parse_time(text: str):
    m = _TIME.search(text)
    if not m:
        m2 = re.search(r"(?<!\d)([01]?\d|2[0-3]):([0-5]\d)(?!\d)", text)
        return f"{int(m2[1]):02d}:{m2[2]}" if m2 else None
    h = int(m[2])
    minute = int(m[4]) if m[4] else (30 if m[3] and "반" in m[3] else 0)
    if m[1] in ("오후", "저녁", "밤") and h < 12:
        h += 12
    if not m[1] and 1 <= h <= 7:
        h += 12  # 업무 시간 가정: '3시'는 15시
    if h > 23 or minute > 59:
        return None
    return f"{h:02d}:{minute:02d}"


_UNITS = {"억": 100_000_000, "만": 10_000, "천": 1_000, "백": 100, None: 1, "": 1}
_AMOUNT = re.compile(r"((?:\d[\d,]*(?:\.\d+)?\s*(?:억|만|천|백)?\s*)+)원")


def amount_of(text: str):
    """'84,000원', '6만원', '3만5천원', '380만 원' → 정수(원)."""
    m = _AMOUNT.search(text)
    if not m:
        return None
    total = 0.0
    for num, unit in re.findall(r"(\d[\d,]*(?:\.\d+)?)\s*(억|만|천|백)?", m.group(1)):
        total += float(num.replace(",", "")) * _UNITS[unit or None]
    return int(round(total)) if total else None


def numbers_in(text: str):
    """문장 속 숫자를 모은다(쉼표 제거). 근거 대조에 쓴다."""
    out = set()
    for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text or ""):
        v = n.replace(",", "")
        out.add(v.lstrip("0") or "0")
    return out
