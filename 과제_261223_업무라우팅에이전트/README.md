# 업무 메시지 라우터 — 나만의 라우팅 에이전트

작은 설비 회사로 들어오는 업무 메시지를 **일정 · 지출 · 지원사업 · 설비 기술**로 나누고, 범주마다 다른 근거 · 도구 · 결과 형식 · 모델로 처리합니다. 애매하거나 위험하거나 범위 밖인 메시지는 **처리하지 않고 사람에게 넘깁니다.**

## 설계 화면

[![설계 화면 — 전체 구조 도면](docs/screens/design.png)](docs/architecture.html)

화면 · 서버 · LangGraph 그래프 · 모델과 도구 · 데이터 · 평가가 한 장에 있습니다. 데모 화면의 **설계 구조** 버튼으로도 열립니다 → [docs/architecture.html](docs/architecture.html)

## 데모 화면

실제 OpenAI로 처리한 결과입니다(2026-12-23). 결과마다 **고른 범주 · 확신도 · 처리 완료/넘김 · 판단 과정 · 근거**가 함께 보입니다.

<table>
<tr>
<td width="50%"><b>① 일정</b> — 규칙으로 분류 → <code>create_event</code> 도구 → 일정 카드<br><img src="docs/screens/demo_1_schedule.png" alt="일정 처리 화면"></td>
<td width="50%"><b>② 지원사업</b> — 공고 폴더만 검색 → 조항을 근거로 답<br><img src="docs/screens/demo_2_grant.png" alt="지원사업 처리 화면"></td>
</tr>
<tr>
<td><b>③ 설비 기술</b> — 매뉴얼 폴더만 검색 → 점검 순서 + 안전 주의 (대형 모델)<br><img src="docs/screens/demo_3_equip.png" alt="설비 기술 처리 화면"></td>
<td><b>④ 넘김</b> — 견본 공고에 없는 질문 → 짐작하지 않고 확인 필요 목록으로<br><img src="docs/screens/demo_4_handoff.png" alt="사람에게 넘긴 화면"></td>
</tr>
</table>

화면 더 보기: [지출 처리](docs/screens/demo_5_expense.png) · [범위 밖 넘김](docs/screens/demo_6_out.png) · [지난 기록 (항목별 20개)](docs/screens/history.png) · [휴대폰 화면](docs/screens/mobile.png) · [첫 화면](docs/screens/top.png)

## 과제 요구사항과 확인할 곳

> ⏳ 표시는 `evaluate.bat`(조정용) · `holdout.bat`(마지막 한 번)을 실행하면 생기는 파일입니다.

### 필수 구현 6단계

| 단계 | 요구사항 | 이렇게 했음 | 바로가기 |
|---|---|---|---|
| 1 | 범주 3~5개 + 어디에도 속하지 않는 범주, 범주별 처리 표 | 4개 + 범위 밖. 범주마다 근거 · 도구 · 결과 형식 · 모델 · 넘기는 경우가 다름. 걸치면 설비 기술 > 지출 > 일정 > 지원사업 | [REPORT 2절](REPORT.md#2-범주-설계) · [처리 코드](core/handlers.py) |
| 2 | 정답 붙인 입력 20건 이상, 조정용과 holdout 나누기 | 30건(조정용 21 · holdout 9), 넘김이 정답 10건, 단어 함정 3건. 범주별 층화, 시드 42, 라우터를 만들기 전에 나눔 | [evalset.csv](data/evalset.csv) · [나눈 코드](tools/split_evalset.py) · [REPORT 3절](REPORT.md#3-평가셋) |
| 3 | 라우터, 애매한 입력을 넘기는 기준 | 규칙(v1·v2·v3) → 애매하면 LLM 5번 투표, 확신도 = 같은 답 비율. 넘길지 정하는 노드(`handoff_gate`)를 분류와 따로 둠 | [agent.py](agent.py) · [규칙](core/rules.py) · [프롬프트 v1](prompts/router_v1.md) · [v2](prompts/router_v2.md) |
| 4 | 고른 범주에 맞는 처리 | 일정 `create_event`, 지출 `append_expense`+계정과목 표, 지원사업·설비 기술 `search_docs`(그 범주 폴더만) | [handlers.py](core/handlers.py) · [docs.py](core/docs.py) · [처리 프롬프트](prompts/) · [공고(견본)](docs/grants/) · [매뉴얼(견본)](docs/manual/) · [계정과목 표](docs/expense_codes.md) |
| 5 | 조정용으로 고친 뒤 holdout으로 최종 점수, 처리 결과를 미리 정한 기준으로 채점, 틀린 사례 원인 기록 | 라우터 7가지 비교(정확도 · macro F1 · 혼동 행렬), τ 표, must_include/must_not_include 코드 채점 + 검증한 LLM 채점기, 실패 원인 분류, holdout 봉인 | [evaluate.py](evaluate.py) · [조정용 보고서 ⏳](reports/tune_report.md) · [holdout 보고서 ⏳](reports/holdout_report.md) · [실험 기록 ⏳](reports/experiments.csv) · [실패 목록 ⏳](reports/failures_tune.csv) · [REPORT 4절](REPORT.md#4-측정-결과) |
| 6 | 입력해 보는 화면, 결과와 함께 범주 · 확신도 · 넘기기 여부 | HTML 화면 + FastAPI 서버. 판단 과정, 근거 줄, 검증, 비용, 항목별 지난 기록 | [web/](web/) · [app.py](app.py) · [위 화면 캡처](#데모-화면) · [REPORT 6절](REPORT.md#6-데모-화면) |
| 선택 | 결과 검증(근거에 없는 숫자 · 내용) | 금액 · 날짜 · 시간 · 숫자를 코드로 입력·근거와 대조 → 1번 다시 → 또 걸리면 넘김 | [verify 노드](agent.py) · [검사 항목](core/handlers.py) |

### 제출물 (과제의 예시 구조와 대응)

| 예시 | 이 저장소 | 설명 |
|---|---|---|
| `data/evalset.csv` | [data/evalset.csv](data/evalset.csv) | 입력, 정답 범주, 넘겨야 하는지, 담을 값, 담으면 안 되는 값, tune/holdout |
| `agent.py` | [agent.py](agent.py) + [core/](core/) | 라우터 · 넘기기 · 범주별 처리 · 검증을 잇는 LangGraph 그래프 |
| `evaluate.py` | [evaluate.py](evaluate.py) | 평가셋 채점 |
| `app.py` | [app.py](app.py) + [web/](web/) | FastAPI 서버 + 프런트엔드 |
| `requirements.txt` | [requirements.txt](requirements.txt) | 필요한 패키지 |
| `REPORT.md` | [REPORT.md](REPORT.md) | 프로젝트 보고서 |

### REPORT.md 일곱 항목

| 항목 | 바로가기 |
|---|---|
| 1. 주제와 입력 | [REPORT 1절](REPORT.md#1-주제와-입력) |
| 2. 범주 설계 (범주 목록 · 이유 · 처리 표) | [REPORT 2절](REPORT.md#2-범주-설계) |
| 3. 평가셋 (만든 방법 · 넘김 정답 · 애매한 입력 · 나눈 방법) | [REPORT 3절](REPORT.md#3-평가셋) |
| 4. 측정 결과 (라우터별 점수 · 고친 기록 · holdout · 처리 채점 · 실패 원인) | [REPORT 4절](REPORT.md#4-측정-결과) |
| 5. 전체 구조도 (Mermaid · 처리 예시 · 넘긴 예시) | [REPORT 5절](REPORT.md#5-전체-구조도) |
| 6. 데모 화면 (만든 방식 · 신경 쓴 점 · 캡처) | [REPORT 6절](REPORT.md#6-데모-화면) |
| 7. 회고 | [REPORT 7절](REPORT.md#7-회고) |

### 채점 기준 세 가지

| 기준 | 충족 조건 | 확인할 곳 |
|---|---|---|
| 엔드투엔드 구동 및 제출물 완결성 | 화면에 입력 → 분류부터 처리 결과까지 한 번에, 범주 · 확신도 · 넘기기 여부 표시. REPORT에 화면 캡처, 범주별 처리 예시, 넘긴 예시. 저장소에 전체 코드와 REPORT | [데모 화면](#데모-화면) · [REPORT 5절](REPORT.md#5-전체-구조도) · [REPORT 6절](REPORT.md#6-데모-화면) · [실행 방법](#실행-windows) |
| 범주 설계 및 범주별 처리의 타당성 | 범주 기준이 타당, 범위 밖 범주 따로, 범주별 근거 · 처리 방식 표, 고른 범주의 근거와 처리만 프롬프트와 실행 경로에 | [REPORT 2절](REPORT.md#2-범주-설계) · [범주별 폴더 고정(`SCOPES`)](core/docs.py) · [범주별 처리 함수](core/handlers.py) |
| 성능 검증 및 실패 분석 | holdout을 따로 두고 정확도 · macro F1 · 혼동 행렬, 처리 결과를 미리 정한 기준으로 채점, 모범 답안으로 채점 기준 확인, 실패 사례를 읽고 원인 기록 | [조정용 보고서 ⏳](reports/tune_report.md) · [holdout 보고서 ⏳](reports/holdout_report.md) · [채점기 확인 답안](data/judge_calibration.csv) · [REPORT 4절](REPORT.md#4-측정-결과) |
| (주의) API 키를 저장소에 올리지 않기 | `.env`는 올리지 않고 `.env.example`만 | [.gitignore](.gitignore) · [.env.example](.env.example) |

## 실행 (Windows)

| 순서 | 할 일 | 파일 |
|---|---|---|
| 1 | 가상환경 · 패키지 설치, `.env` 만들기 (메모장이 열리면 `OPENAI_API_KEY=` 뒤에 키를 넣고 저장) | `setup.bat` |
| 2 | 데모 화면 켜기 → 브라우저에서 http://127.0.0.1:8023 (끌 때는 검은 창에서 Ctrl+C 또는 `stop.bat`) | `start.bat` |
| 3 | 조정용 평가셋 채점 (라우터 비교 · τ 표 · 처리 채점 · 실패 목록) | `evaluate.bat` |
| 4 | 고치는 일을 마친 뒤 holdout 을 **한 번만** 채점 | `holdout.bat` |
| (선택) | 항목별 케이스 20개씩(100건)을 실제로 돌려 화면의 '지난 기록'에 쌓기. 평가셋과 다른 문장이고 채점에는 쓰지 않음 | `cases.bat` |

맥·리눅스: `python -m venv .venv && .venv/bin/pip install -r requirements.txt`, `cp .env.example .env`, `python -m uvicorn app:app --port 8023`, `python evaluate.py`.

키 없이 배선만 보려면: `python tests/test_offline.py`, `python evaluate.py --rules-only`, `python evaluate.py --fake`(가짜 모델, 점수로 쓰지 않음).

## 기록 100건과 비슷한 질문

`data/history_seed.db`에 **서로 다른 기록 100건**(항목별 20건)이 들어 있습니다. 처음 켜면 이 100건이 '지난 기록'으로 보이고, 비슷한 메시지가 오면 이 DB를 참고해 답합니다([core/memory.py](core/memory.py)).

**똑같은 질문**에는 LLM을 부르지 않고 저장된 결과를 그대로 돌려줍니다(띄어쓰기 · 끝 문장부호는 무시). 새로 처리해 지난 기록에 쌓인 질문도 같습니다. 단, "내일 3시"처럼 가리키는 날짜가 달라진 일정 · 지출은 새 날짜로 다시 처리합니다.

| 기록의 항목 | **비슷한** 메시지가 오면 |
|---|---|
| 지원사업 · 설비 기술 · 범위 밖 | 저장된 답을 돌려줌. 사업 · 설비 이름이 같고 LLM 5표 중 4표 이상이 같은 기록을 고를 때만 |
| 일정 · 지출 | 범주만 참고하고 날짜 · 금액은 새 메시지로 다시 처리 |

- 100건 중 78건은 에이전트가 실제로 처리한 결과이고, 22건(견본 공고에 없는 사업 2건, 범위 밖 20건)은 사람이 쓴 안내 답입니다. 모르는 마감일은 지어내지 않고 확인할 곳을 알려 줍니다.
- 위험 단어와 100만 원 초과 지출은 비슷한 기록이 있어도 사람에게 넘깁니다. 비슷한 기록이 없으면 원래 흐름대로 처리합니다.
- 근거 문서의 줄이 바뀌면 그 기록의 답은 쓰지 않습니다. 평가(`evaluate.py`)에서는 이 기능을 끕니다.
- 기록을 바꾸려면 [data/history_seed.csv](data/history_seed.csv)를 고치고 `python tools/build_history.py`를 실행합니다. 지난 기록을 100건으로 되돌리려면 서버를 끄고 `python tools/build_history.py --reset`을 실행합니다(이전 기록은 백업).
- 확인: `python tools/check_recall.py` (비슷한 문장 · 다른 문장 41건, OpenAI를 부름)

## 관련 문서

| 문서 | 내용 |
|---|---|
| [docs/architecture.html](docs/architecture.html) | 설계 화면 (위 그림) |
| [설계서 PDF](docs/%EC%97%85%EB%AC%B4%20%EB%A9%94%EC%8B%9C%EC%A7%80%20%EB%9D%BC%EC%9A%B0%ED%84%B0_%EC%84%A4%EA%B3%84%EC%84%9C.pdf) | 메인 화면 · 도면 · 범주 · 평가 · 법적 검토를 묶은 17쪽 설계서 |
| [docs/diagrams/](docs/diagrams/) | 설계 단계 도면 A-00 ~ A-05 (SVG · PNG) |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · [docs/추가제안.md](docs/%EC%B6%94%EA%B0%80%EC%A0%9C%EC%95%88.md) | 구현 전에 쓴 설계 메모와 추가 제안 |
| [data/demo_cases.csv](data/demo_cases.csv) | 데모용 케이스 100건 (항목별 20개) |

## 파일

```
agent.py            LangGraph 그래프: 전처리 → 규칙 → LLM 투표 → 넘기기 판단 → 범주별 처리 → 검증 → (확인 필요)
app.py              FastAPI 서버: web/ 화면과 /api/route, /api/history, /api/confirm, /api/handoffs
evaluate.py         채점: 라우터 비교, 확신도 확인, τ 표, 처리 채점(채점기 검증 포함), 실패 목록, holdout 봉인
run_cases.py        항목별 케이스 100건 실행 → data/runs.db(지난 기록), reports/cases_last.csv
core/
  config.py         설정(.env), 범주, 우선순위, 모델, 가격
  llm.py            OpenAI 호출(옵션 자동 맞춤, 토큰·비용·시간 기록), 오프라인 가짜 모델
  rules.py          규칙 필터 v1·v2·v3, 개인정보 가리기, 날짜·시간·금액 읽기
  docs.py           search_docs — 범주에 연결된 문서 폴더만 읽음
  memory.py         기록 100건에서 비슷한 질문 찾기
  handlers.py       범주별 처리(도구 호출)와 코드 검증
  store.py          data/runs.db (실행 · 넘긴 건 · 비용 · 지난 기록), 확인한 일정·지출 CSV
prompts/            라우터 v1·v2, 범주별 처리, 채점기 프롬프트
data/evalset.csv    평가셋 30건 (정답 범주, 넘겨야 하는지, 담을 값, 담으면 안 되는 값, tune/holdout)
data/judge_calibration.csv  채점기 확인용 모범·나쁜 답안 10건
data/history_seed.csv · .db  서로 다른 기록 100건 (질문 목록 · 처리 결과 DB)
data/demo_cases.csv 데모용 케이스: 일정·지출·지원사업·설비 기술·범위 밖 20개씩 (넘김이 맞는 것 포함)
docs/grants, docs/manual, docs/expense_codes.md   범주별 근거 문서 (견본)
docs/screens/       README · REPORT에 쓰는 화면 캡처
web/                데모 화면 (HTML · CSS · JS)
reports/            채점 결과 (보고서, 혼동 행렬 그림, 실험 기록)
tools/build_history.py  기록 100건 만들기 · 지난 기록 되돌리기
tools/check_recall.py   비슷한 질문 찾기 확인
tools/split_evalset.py  평가셋을 조정용·holdout으로 나눈 코드 (시드 42, 범주별 층화)
```

## 지키는 것

- API 키는 `.env`에만 둡니다. `.env`, `data/runs.db`, 사용 기록 CSV는 저장소에 올리지 않습니다(`.gitignore`).
- LLM에는 이름 · 전화 · 계좌 · 이메일을 가린 문장만 보냅니다. 실행 기록에도 가린 문장만 남깁니다.
- 캘린더 · 지출 기록은 모델이 바로 쓰지 않고, 사람이 화면에서 버튼을 누를 때만 CSV에 추가합니다.
- 공고문 · 매뉴얼 · 계정과목 표는 실습용 **견본**입니다. 실제로 쓸 때는 공식 원문으로 바꿉니다.
