"""설정과 코드로 지키는 값. 프롬프트가 아니라 여기 적힌 값이 멈춤 기준과 상한을 정한다."""
import os
import re
from pathlib import Path

from dotenv import dotenv_values, load_dotenv

ROOT = Path(__file__).resolve().parent
CATALOG = ROOT / "catalog"
DATA = ROOT / "data"
OUTPUT = ROOT / "output"
OUTPUT.mkdir(exist_ok=True)

# 체크포인터 파일. 대기 중인 건이 여기 남아서 프로그램을 껐다 켜도 이어 갈 수 있다.
# 요청 원문(가린 이름)이 들어가므로 저장소에는 올리지 않는다(.gitignore).
CHECKPOINT_DB = Path(os.getenv("CHECKPOINT_DB") or (ROOT / "data" / "checkpoints.sqlite"))
# 가짜 기관 서버가 받은 요청(인증 발송·결제·발급)을 적는 곳. 실제 기관으로는 아무것도 나가지 않는다.
OUTBOX = Path(os.getenv("OUTBOX") or (OUTPUT / "outbox.jsonl"))

# API 키 찾는 순서: 이 폴더의 .env → 같은 강의(06_에이전트 팀 꾸리기)의 05 과제 폴더 .env → Windows 환경 변수.
# 키 값은 읽어서 보여 주지 않고, 어디서 찾았는지만 화면과 보고서에 적는다.
KEY_SOURCE = "Windows 환경 변수" if os.getenv("OPENAI_API_KEY") else "없음"
_course = ROOT.parent.parent / "05_딥리서치 에이전트 만들기"
for _p in [ROOT / ".env",
           _course / "과제_121230_patents agents" / ".env",
           _course / "학습데모" / "딥리서치_웹앱" / ".env"]:
    try:
        if _p.exists() and (dotenv_values(_p).get("OPENAI_API_KEY") or "").strip():
            load_dotenv(_p, override=True)
            KEY_SOURCE = ".env (이 폴더)" if _p.parent == ROOT else str(_p.relative_to(ROOT.parent.parent))
            break
    except OSError:
        pass

# MOCK_LLM=1 이면 LLM 대신 규칙으로 흉내 낸다. 구조 시험용이며 평가 결과로 쓰지 않는다.
MOCK = os.getenv("MOCK_LLM") == "1" or not os.getenv("OPENAI_API_KEY")
PLAN_MODEL = os.getenv("PLAN_MODEL") or "gpt-5.6-luna"

# ── 코드로 지키는 값 ─────────────────────────────────────────
MONEY_LIMIT = int(os.getenv("MONEY_LIMIT") or 0)   # 유료 수수료 합계가 이 값을 넘으면 멈춘다(0이면 한 푼이라도)
MAX_REJUDGE = 2                                    # 다시 판정은 두 번까지. 세 번째는 반려로 보낸다
MAX_DOCS = 15                                      # 한 요청에 계획할 수 있는 서류 수 상한
# 운영에 쓰는 멈춤 기준 묶음: 환경 변수 → evaluate.py가 고른 값(output/eval.json) → P5
def _chosen_preset():
    import json
    p = OUTPUT / "eval.json"
    try:
        return json.loads(p.read_text(encoding="utf-8")).get("recommended") if p.exists() else None
    except (OSError, ValueError):
        return None


GATE_PRESET = os.getenv("GATE_PRESET") or _chosen_preset() or "P5"

PRICE = {"gpt-5.6-terra": (2.5, 15.0), "gpt-5.6-luna": (1.0, 6.0)}  # 백만 토큰당 달러(추정용)


def chat(model: str = PLAN_MODEL):
    from langchain_openai import ChatOpenAI
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        raise RuntimeError("OPENAI_API_KEY 가 없습니다. 이 폴더의 .env 에 넣어 주세요 (.env.example 참고).")
    return ChatOpenAI(model=model, api_key=key, timeout=120, max_retries=2, use_responses_api=True)


def safe_error(e: Exception) -> str:
    """오류 문장에 섞인 키 조각을 가린다."""
    return re.sub(r"sk-[\w*\-]+", "sk-***", f"{type(e).__name__}: {e}")[:300]


def cost(model: str, tin: int, tout: int) -> float:
    pi, po = PRICE.get(model, (0, 0))
    return round(tin / 1e6 * pi + tout / 1e6 * po, 5)
