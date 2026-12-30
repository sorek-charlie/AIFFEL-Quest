"""설정과 코드로 막는 상한 (프롬프트가 아니라 코드가 지키는 값)."""
import os
from pathlib import Path

from dotenv import dotenv_values, load_dotenv

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OUTPUT = ROOT / "output"
RUNS = OUTPUT / "runs"

# API 키 우선순위: 이 폴더의 .env → 같은 강의 폴더의 딥리서치 웹앱 .env → Windows 환경 변수.
# 파일에 키가 있으면 환경 변수에 남아 있는 옛 키보다 파일을 먼저 쓴다. 키는 저장소에 올리지 않는다.
KEY_SOURCE = "Windows 환경 변수" if os.getenv("OPENAI_API_KEY") else "없음"
for _p in [ROOT / ".env", ROOT.parent / "학습데모" / "딥리서치_웹앱" / ".env"]:
    if _p.exists() and (dotenv_values(_p).get("OPENAI_API_KEY") or "").strip():
        load_dotenv(_p, override=True)
        KEY_SOURCE = str(_p.relative_to(ROOT.parent)) if _p.parent != ROOT else ".env (이 폴더)"
        break

MOCK = os.getenv("MOCK_LLM") == "1"          # 1이면 LLM 없이 규칙으로 흉내 낸다(구조 시험용)
BIG_MODEL = os.getenv("COORDINATOR_MODEL") or "gpt-5.6-terra"   # 코디네이터: 판단(나누기·종합)
SMALL_MODEL = os.getenv("WORKER_MODEL") or os.getenv("RESEARCHER_MODEL") or "gpt-5.6-luna"  # 워커: 많이 읽기
BASELINE_MODEL = os.getenv("BASELINE_MODEL") or BIG_MODEL      # 단일 에이전트: 팀의 큰 모델을 준다

# ── 코드로 막는 것 ──────────────────────────────────────────────
CANDIDATES = 60            # 기획 노드가 검색으로 받는 후보 특허 수
MAX_TASKS = 6              # 코디네이터가 만들 수 있는 과제(워커) 수
MAX_PATENTS_PER_TASK = 8   # 워커 한 명이 맡는 특허 수
WORKER_READ_LIMIT = 5      # 워커 한 명의 read_patents 호출 상한 (ToolCallLimitMiddleware)
READ_BATCH = 4             # read_patents 한 번에 읽는 특허 수
SECTION_CHARS = 1100       # 한 특허 한 부분을 돌려줄 때 최대 글자 수
MAX_REDO = 1               # 다시 맡기기는 과제마다 한 번까지
REDO_QUOTE_FAIL = 0.34     # 근거 문장이 원문에 없는 행이 이 비율을 넘으면 다시 맡김
REDO_MIN_COVERAGE = 0.6    # 맡은 특허 가운데 행을 돌려준 비율이 이보다 낮으면 다시 맡김
SEARCH_K = 15              # search_patents 한 번이 돌려주는 특허 수

# 비용 추정용(백만 토큰당 달러, 공개 가격이 바뀌면 고친다)
PRICE = {
    "gpt-5.6-terra": (2.5, 15.0),
    "gpt-5.6-luna": (1.0, 6.0),
}


def chat(model: str):
    if model.startswith("claude"):     # 선택 과제: 다른 회사 모델 (langchain-anthropic, ANTHROPIC_API_KEY)
        from langchain_anthropic import ChatAnthropic
        key = os.getenv("ANTHROPIC_API_KEY")
        if not key:
            raise RuntimeError("ANTHROPIC_API_KEY 가 없습니다. 이 폴더의 .env 에 넣어 주세요.")
        return ChatAnthropic(model=model, api_key=key, timeout=180, max_retries=2, max_tokens=8000)
    from langchain_openai import ChatOpenAI
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        raise RuntimeError("OPENAI_API_KEY 가 없습니다. 이 폴더의 .env 에 넣어 주세요 (.env.example 참고).")
    return ChatOpenAI(model=model, api_key=key, timeout=180, max_retries=2, use_responses_api=True)


def safe_error(e: Exception) -> str:
    """오류 문장에 섞인 키 조각을 가린다."""
    import re
    return re.sub(r"sk-[\w*\-]+", "sk-***", f"{type(e).__name__}: {e}")[:300]


def cost(model: str, tin: int, tout: int) -> float:
    pi, po = PRICE.get(model, (0, 0))
    return round(tin / 1e6 * pi + tout / 1e6 * po, 4)
