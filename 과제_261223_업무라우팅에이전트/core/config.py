"""설정값. 모두 .env에서 바꿀 수 있다. API 키는 코드에 적지 않는다."""
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
DATA = ROOT / "data"
DOCS = ROOT / "docs"
PROMPTS = ROOT / "prompts"
REPORTS = ROOT / "reports"
DB_PATH = DATA / "runs.db"
SEED_PATH = DATA / "history_seed.db"  # 서로 다른 기록 100건. 처음 켤 때의 지난 기록이자 비슷한 질문의 답

# 범주 (1단계 표와 같은 이름)
CATS = ["일정", "지출", "지원사업", "설비 기술"]
OUT = "범위 밖"
LABELS = CATS + [OUT]
PRIORITY = ["설비 기술", "지출", "일정", "지원사업"]  # 두 범주에 걸치면 앞쪽을 고른다
KIND = {"일정": "schedule", "지출": "expense", "지원사업": "grant", "설비 기술": "equip"}


def _f(name, default):
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return float(default)


# 조정용 채점(evaluate.py)이 고른 설정이 있으면 서버도 그 설정을 쓴다. .env에 적은 값이 먼저다.
try:
    import json as _json
    _CHOSEN = _json.loads((REPORTS / "chosen.json").read_text(encoding="utf-8"))
except (OSError, ValueError):
    _CHOSEN = {}

# 라우터와 넘기기 기준
TAU = _f("ROUTER_TAU", str(_CHOSEN.get("tau", "0.6")))  # 확신도가 이보다 낮으면 사람에게 넘김
VOTES = int(_f("ROUTER_VOTES", "5"))                # LLM 투표 수
VOTE_TEMPERATURE = _f("ROUTER_TEMPERATURE", "0.7")  # 투표 다양성
ROUTER_PROMPT = os.getenv("ROUTER_PROMPT") or _CHOSEN.get("prompt", "router_v2")
RULES_VERSION = os.getenv("RULES_VERSION") or _CHOSEN.get("rules", "v3")  # v1·v2·v3 설명은 core/rules.py
EXPENSE_LIMIT = int(_f("EXPENSE_LIMIT", "1000000"))  # 이보다 큰 지출은 사람에게 넘김

# 모델 (범주마다 다른 모델을 쓴다)
MODEL_ROUTER = os.getenv("MODEL_ROUTER", "gpt-5.4-mini")
MODEL_SMALL = os.getenv("MODEL_SMALL", "gpt-5.4-mini")    # 일정, 지출
MODEL_MEDIUM = os.getenv("MODEL_MEDIUM", "gpt-5.4-mini")  # 지원사업
MODEL_LARGE = os.getenv("MODEL_LARGE", "gpt-5.4")         # 설비 기술
MODEL_JUDGE = os.getenv("MODEL_JUDGE", "gpt-5.4")         # 채점기
REASONING_EFFORT = os.getenv("REASONING_EFFORT", "none")  # 투표에 temperature를 쓰려면 none
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "openai")         # openai | fake(오프라인 시험용)

# 100만 토큰당 달러 (입력/출력). 공식 가격표를 보고 .env의 MODEL_PRICES로 고친다.
# 예: MODEL_PRICES=gpt-5.4-mini:0.75/4.5,gpt-5.4:2.5/15
# 2026-12 OpenAI 모델 페이지 기준. 가격이 바뀌면 .env의 MODEL_PRICES로 덮어쓴다.
DEFAULT_PRICES = {"gpt-5.4-mini": (0.75, 4.5), "gpt-5.4-nano": (0.2, 1.25), "gpt-5.4": (2.5, 15.0)}


def prices():
    p = dict(DEFAULT_PRICES)
    for part in os.getenv("MODEL_PRICES", "").split(","):
        if ":" in part and "/" in part:
            name, v = part.split(":", 1)
            a, b = v.split("/", 1)
            try:
                p[name.strip()] = (float(a), float(b))
            except ValueError:
                pass
    return p


KST = timezone(timedelta(hours=9))
DAY_NAMES = "월화수목금토일"


def today() -> date:
    """오늘 날짜(한국 시간). 평가를 다시 돌릴 때 같은 날짜를 쓰려면 ROUTER_TODAY=2026-12-23."""
    fixed = os.getenv("ROUTER_TODAY", "").strip()
    if fixed:
        return date.fromisoformat(fixed)
    return datetime.now(KST).date()



def prompt(name: str) -> str:
    return (PROMPTS / f"{name}.md").read_text(encoding="utf-8")


def model_tier(model: str) -> str:
    if model == MODEL_LARGE and MODEL_LARGE != MODEL_SMALL:
        return "대형"
    if model == MODEL_MEDIUM and MODEL_MEDIUM != MODEL_SMALL:
        return "중형"
    return "소형"
