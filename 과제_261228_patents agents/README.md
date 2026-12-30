# Leachate Treatment Patent Matrix Builder — 오케스트레이터-워커 에이전트 팀

모두의강의 「에이전트 팀 꾸리기」 노드05 딥리서치 에이전트 만들기 [프로젝트] 과제입니다.
실습의 리서처 자리에 **특허 공보를 읽고 표를 채우는 워커**를 두고, 국내 침출수 특허 1,000건(11,392쪽, 공백 뺀 1,032만 자)에서
처리 방식별 운전 조건·제거율 매트릭스를 만드는 에이전트 팀을 LangGraph로 만들었습니다. 같은 조건의 단일 에이전트와도 비교합니다.

```
질문 ─▶ plan(코디네이터 gpt-5.6-terra: 검색어 → 후보 60건 → 처리 방식별 과제)
          │ Send (워커 gpt-5.6-luna, 동시에)
          ▼
        worker × N ─▶ review(코드: 근거 문장·숫자 원문 대조, 다시 맡기기 1번) ─▶ synthesize(표·범위는 코드, 답은 코디네이터, 숫자 재대조)
```

## 폴더

| 파일 | 하는 일 |
|---|---|
| `build_corpus.py` | 공보 PDF 1,000건 → `data/corpus.jsonl` (청구항·효과·실시예·도면 설명·운전 조건 문장으로 나눔, LLM 안 씀) |
| `corpus.py` | BM25 검색, 부분 읽기, 근거 문장·숫자 원문 대조 |
| `agents.py` | 도구(`search_patents`, `read_patents`), 구조화 출력 형식, 프롬프트, 코디네이터·워커·단일 에이전트 |
| `checks.py` | 점검과 종합의 코드 계산: 대조, 다시 맡길지 판정, 운전 조건 범위, 요약 숫자 대조 |
| `graph.py` | 기획·워커·점검·종합 노드 (LangGraph `Send`로 워커 동시 실행) |
| `baseline.py` | 같은 도구·호출 예산의 단일 에이전트 |
| `compare.py` | 핵심 입력 4개 × 2회 + 추가 데모 입력 20개 × 1회 실행, 지표 계산 → `output/compare.json`, `output/compare.md` |
| `make_report.py` | 실행 기록 → `과제제출/과제결과00~07_*.html`, `REPORT.md` |
| `app.py`, `web/` | 데모 화면 (FastAPI + HTML) |
| `data/inputs.json` | 넣어 본 입력 24개(핵심 4 + 데모 20)와 입력마다 사람이 나눠 본 분업 |
| `config.py` | 모델과 코드로 막는 상한 |
| `tests/` | 가짜 모델로 create_agent·ToolCallLimitMiddleware·구조화 출력 연결 시험 |

## 실행 (Windows)

1. 이 폴더에 `.env`를 만들고 `OPENAI_API_KEY=`를 넣습니다 (`.env.example` 참고). 같은 강의 폴더의 `학습데모\딥리서치_웹앱\.env`가 있으면 그 키를 대신 읽습니다. 키는 저장소에 올리지 않습니다.
2. `실행_비교.bat` — 처음 한 번 `.venv`를 만들고, 팀과 단일 에이전트를 핵심 4개 × 2회 + 데모 20개 × 1회 돌려 `output/`에 기록한 뒤 `과제제출/` HTML을 다시 만듭니다. 중간에 멈춰도 다시 실행하면 끝난 실행은 건너뜁니다.
3. `실행_데모.bat` — http://127.0.0.1:8765 데모 화면. 저장된 실행을 불러오거나 새 질문을 넣어 실행합니다.

말뭉치(`data/corpus.jsonl`)와 공보 PDF는 저장소에 올리지 않았습니다. `침출수_데이터셋_1000건/`(metadata.jsonl + PDF/)를 이 폴더에 두고 `python build_corpus.py`를 돌리면 다시 만들어집니다.
LLM 없이 구조만 시험하려면 `MOCK_LLM=1`을 켜고 `python compare.py --runs 1` 또는 `python -m pytest -q tests`.

결과와 판단은 [REPORT.md](REPORT.md)와 `과제제출/과제결과00_목차와 채점 기준.html`부터 시작하는 HTML 8쪽에 있습니다.
