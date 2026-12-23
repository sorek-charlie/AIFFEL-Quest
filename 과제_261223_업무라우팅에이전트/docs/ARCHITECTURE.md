# 업무 메시지 라우터 — 아키텍처

> 나는 **텔레그램·웹으로 들어온 업무 메시지**를 **일정 · 지출 · 지원사업 · 설비 기술**로 나누고, 범주마다 **캘린더 등록 · 지출 기록 · 공고문 근거 답변 · 설비 점검 안내**를 한다. 애매하거나 범위 밖인 메시지는 **처리하지 않고 확인 필요 큐로 넘겨 담당자가 고른다.**
>
> 제안 주제입니다. 주제를 바꾸면 범주 칸과 처리 칸만 바뀌고 나머지 구조는 그대로 씁니다.

도면 전체를 한 화면에서 보려면 `docs/architecture.html`을 브라우저로 여세요.

## 도면 목록

| 번호 | 도면 | 파일 |
|---|---|---|
| A-00 | 전체 AI 아키텍처 | ![A-00](diagrams/A00_overview.png) |
| A-01 | 풀스택 구성 | ![A-01](diagrams/A01_fullstack.png) |
| A-02 | LLM 시스템 | ![A-02](diagrams/A02_llm_system.png) |
| A-03 | 에이전트 그래프 (LangGraph) | ![A-03](diagrams/A03_agent_graph.png) |
| A-04 | 하네스 · MCP · API | ![A-04](diagrams/A04_harness_mcp_api.png) |
| A-05 | 평가 파이프라인 | ![A-05](diagrams/A05_evaluation.png) |

## 전체 구조 (Mermaid)

```mermaid
flowchart LR
  U[사용자] -->|입력| W[웹 데모 화면]
  T[텔레그램 봇 · 선택] -.->|웹훅| API
  W <-->|POST /api/route| API[FastAPI 서버<br/>키는 .env에만]
  API <-->|run_graph| P
  subgraph G[LangGraph 에이전트 · agent.py]
    P[전처리<br/>개인정보 가림] --> R[라우터<br/>규칙 → LLM 분류]
    R --> H{넘기기 판단<br/>확신도 < τ · 범위 밖 · 위험}
    H -->|일정| C1[일정 처리<br/>캘린더 도구]
    H -->|지출| C2[지출 처리<br/>지출 시트 도구]
    H -->|지원사업| C3[지원사업 처리<br/>공고문 해당 절]
    H -->|설비 기술| C4[설비 기술 처리<br/>매뉴얼 해당 장]
    C1 & C2 & C3 & C4 --> V[결과 검증<br/>숫자 · 날짜 · 근거]
    H -->|넘김| Q[확인 필요 큐]
  end
  Q -->|알림| S[담당자]
  R -.-> M1[(소형 LLM)]
  C3 -.-> M2[(중형 LLM)]
  C4 -.-> M3[(대형 LLM)]
  G <-->|읽기 · 기록| DB[(SQLite · docs · prompts · logs)]
  EV[evaluate.py<br/>조정용 반복 · holdout 1회] -->|같은 그래프로 채점| G
```

## 에이전트 그래프 (Mermaid) — REPORT.md 5항목용

```mermaid
flowchart TD
  START((START)) --> normalize
  normalize --> rule_router
  rule_router -->|확실: 규칙 범주| handoff_gate
  rule_router -->|불확실| llm_router
  llm_router -->|범주 · 확신도 다섯 번 투표| handoff_gate
  handoff_gate -->|schedule| schedule
  handoff_gate -->|expense| expense
  handoff_gate -->|grant| grant
  handoff_gate -->|equipment| equipment
  handoff_gate -->|"τ 미만 · 범위 밖 · 위험"| human_queue
  schedule --> verify
  expense --> verify
  grant --> verify
  equipment --> verify
  verify -->|통과| END((END))
  verify -->|"실패 → 1번 다시 만들기"| verify
  verify -->|두 번 실패| human_queue
  human_queue -->|"interrupt() · 담당자 확인"| END2((END · 확인 필요))
```

### GraphState

| 필드 | 뜻 |
|---|---|
| `message` | 받은 원문 |
| `masked` | 개인정보를 가린 문장 (LLM에는 이것만 보냄) |
| `rule_hit` | 규칙이 고른 범주 (없으면 비움) |
| `votes` | LLM 다섯 표 |
| `category` | 최종 범주 |
| `confidence` | 0~1, 다수 범주 표 수 ÷ 5 |
| `handoff` / `reason` | 넘김 여부와 이유 |
| `context` | 고른 범주의 문서 부분만 |
| `result` | 범주별 결과 (범주마다 다른 스키마) |
| `checks` / `retries` | 검증 결과, 다시 만든 횟수 |
| `cost` | 노드별 토큰 · 원 · ms |

## 범주 설계표

| 범주 | 예시 입력 | 읽는 근거 | 도구 | 결과 형식 | 모델 | 이럴 땐 넘김 |
|---|---|---|---|---|---|---|
| 일정 | 내일 3시 김포 현장 미팅 잡아 줘 | 없음 (입력 + 오늘 날짜) | `create_event` | 일정 카드: 제목·시작·끝·장소·참석자 | 소형 | 날짜나 시간을 못 찾음 |
| 지출 | 어제 거래처 점심 48,000원 법카 | 계정과목 표 (`docs/expense_codes.md`) | `append_expense` | 지출 행: 날짜·금액·거래처·계정·결제수단 | 소형 | 금액 없음 · 100만 원 초과 |
| 지원사업 | 경기도 스마트공장 지원 마감 언제야? | 공고문 중 해당 사업의 절 (`docs/grants/`) | `search_docs` | 세 줄 답 + 근거 인용 + 마감일 | 중형 | 근거 절을 못 찾음 |
| 설비 기술 | RO 막 차압이 1.8bar까지 올랐어 | 설비 매뉴얼 중 해당 장: 전기분해·UV·RO·유량 | `search_docs` (장 지정) | 점검 체크리스트 + 안전 주의 | 대형 | 감전·누수·약품 같은 위험어 |
| 범위 밖 | 주말에 볼 영화 추천해 줘 / 그거 처리해 줘 | 읽지 않음 | 없음 | 처리하지 않음 · 넘긴 이유 | 쓰지 않음 | 항상 넘김 |

**두 범주에 걸칠 때 우선순위:** 설비 기술(안전) > 지출(돈) > 일정(시간) > 지원사업. 요청이 여러 개 섞이면 우선순위가 높은 하나만 처리하고 결과에 "추가 요청 있음"을 표시합니다. 모든 범주에 공통으로 확신도가 τ보다 낮으면 넘깁니다.

모델 칸의 소형·중형·대형은 등급입니다. 실제 모델 이름은 `.env`에서 정합니다.

## 평가셋 권장 구성

- 30건: 범주별 5건(20) + 범위 밖 5건 + 두 범주에 걸친 애매한 입력 5건
- 층화 분할: 조정용 21건 / holdout 9건 (seed 고정)
- 열: `id, text, label, must_include, must_not_include, split`
- holdout은 4단계 개선이 끝난 뒤 한 번만 채점합니다.

## 폴더 구조 (제안)

```
261223/
├── agent/            # graph.py · router.py · handoff.py · handlers/ · tools.py · verify.py
├── server/           # FastAPI (main.py) — web/ 도 같이 제공
├── web/              # index.html · app.js · style.css
├── data/             # evalset.csv (holdout은 split 열로 구분) · expenses.csv
├── docs/             # 근거 문서 · 이 파일 · architecture.html · diagrams/
├── prompts/          # 범주별 프롬프트 (버전 기록)
├── reports/          # 채점 결과 · experiments.csv
├── tests/
├── evaluate.py
├── start.bat
├── requirements.txt
├── .env.example      # 키 이름만, 값 없음
└── REPORT.md
```
