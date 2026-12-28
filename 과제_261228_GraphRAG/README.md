# 감독·배우 콤비 탐색 에이전트

영화 팬이 **감독과 배우의 단골 콤비를 찾도록** 돕는 GraphRAG 에이전트입니다. 이를 위해 영화 그래프에 함께한 횟수를 담은 **`WORKED_WITH` 관계**를 더했습니다.

## ▶ 바로 실행하기

### [웹 실행판 열기](https://sorek-charlie.github.io/AIFFEL-Quest/%EA%B3%BC%EC%A0%9C_261228_GraphRAG/demo.html)

내려받거나 설치할 것이 없습니다. 링크를 누르면 브라우저에서 바로 열립니다.

| 바로 열기 | 볼 수 있는 것 |
|---|---|
| **[웹 실행판](https://sorek-charlie.github.io/AIFFEL-Quest/%EA%B3%BC%EC%A0%9C_261228_GraphRAG/demo.html)** | 질문을 넣으면 질문 읽기 → 그래프 조회 → 답하기가 차례로 움직입니다 |
| **[바꾸기 전 그래프](https://sorek-charlie.github.io/AIFFEL-Quest/%EA%B3%BC%EC%A0%9C_261228_GraphRAG/output/before.html)** | 원래 스키마의 김지운 주변 그래프 (끌고 확대할 수 있음) |
| **[바꾼 뒤 그래프](https://sorek-charlie.github.io/AIFFEL-Quest/%EA%B3%BC%EC%A0%9C_261228_GraphRAG/output/after.html)** | `WORKED_WITH`를 더한 김지운 주변 그래프 |

[![웹 실행판](output/web_after.png)](https://sorek-charlie.github.io/AIFFEL-Quest/%EA%B3%BC%EC%A0%9C_261228_GraphRAG/demo.html)

> 웹 실행판은 `agent.py`의 규칙을 자바스크립트로 옮긴 것입니다. 질문 612개를 두 그래프에 넣은 1,224건에서 원본과 답이 모두 같았습니다. LangGraph로 실행되는 원본 데모는 `app.py`이며 [내 컴퓨터에서 실행](#내-컴퓨터에서-실행)에 방법이 있습니다. API 키는 쓰지 않습니다.

## 결과 한눈에

| | 바꾸기 전 | 바꾼 뒤 |
|---|---:|---:|
| 노드 / 엣지 | 1,640 / 2,343 | 1,093 / 1,928 |
| `WORKED_WITH` | 0 | **638** |
| 확인 문항 9건 (맞음 / 일부 / 틀림) | 4 / 3 / 2 | **7 / 1 / 1** |
| "송강호와 가장 많이 작업한 감독은?" | 봉준호 4편 (틀림, 조회가 잘림) | **김지운 5편 (맞음)** |

## 필수 구현 6단계

| 단계 | 요구사항 | 이렇게 했음 | 바로가기 |
|---|---|---|---|
| 1. 만들 것 정하기 | 기능과 그래프에 던질 질문 | 감독·배우 콤비 탐색, 질문 4개와 원래 스키마로 답할 수 있는지 | [REPORT 1절](REPORT.md#1-만든-것) |
| 2. 스키마 바꾸기 | 노드·관계·속성 하나 이상과 이유 | `(감독)-[WORKED_WITH {count, films}]->(배우)` 638개를 있는 관계에서 계산. `WON_AWARD` 등 4개를 빼고 그 대가를 적음 | [build_graph.py](build_graph.py) · [REPORT 2절](REPORT.md#2-스키마-변경) |
| 3. 시각화로 비교하기 | 전과 후를 같은 조건으로 | 같은 시작 노드(김지운), 반경 1, 노드 상한 60. 횟수만큼 굵은 빨간 선 | [visualize.py](visualize.py) · [전](https://sorek-charlie.github.io/AIFFEL-Quest/%EA%B3%BC%EC%A0%9C_261228_GraphRAG/output/before.html) · [후](https://sorek-charlie.github.io/AIFFEL-Quest/%EA%B3%BC%EC%A0%9C_261228_GraphRAG/output/after.html) · [개수 변화](output/counts.csv) · [REPORT 3절](REPORT.md#3-시각화-비교) |
| 4. 에이전트 만들기 | 그래프를 조회하는 노드가 든 LangGraph | `understand → retrieve → generate`, 비어 있으면 `no_evidence` | [agent.py](agent.py) · [REPORT 4절](REPORT.md#4-에이전트-구조) |
| 5. 확인 문항으로 점검하기 | 8건 정도를 전과 후에 넣어 비교 | 9건. 기대 결과, 따라갈 관계, 틀린 원인을 적고 조회 상한도 바꿔 봄 | [checks.csv](data/checks.csv) · [evaluate.py](evaluate.py) · [results.csv](output/results.csv) · [상한 실험](output/limit_sensitivity.csv) · [REPORT 5절](REPORT.md#5-확인-결과) |
| 6. 데모 화면 | 결과와 함께 삼중항과 그래프 | Streamlit 화면과 웹 실행판 | [app.py](app.py) · [웹 실행판](https://sorek-charlie.github.io/AIFFEL-Quest/%EA%B3%BC%EC%A0%9C_261228_GraphRAG/demo.html) · [REPORT 6절](REPORT.md#6-데모와-회고) |
| 선택 과제 | 문서에서 새 관계를 뽑아 비용과 결과 비교 | 하지 않음 | |

## 스키마를 바꾸기 전과 후

| 바꾸기 전 | 바꾼 뒤 |
|---|---|
| [![바꾸기 전](output/before.png)](https://sorek-charlie.github.io/AIFFEL-Quest/%EA%B3%BC%EC%A0%9C_261228_GraphRAG/output/before.html) | [![바꾼 뒤](output/after.png)](https://sorek-charlie.github.io/AIFFEL-Quest/%EA%B3%BC%EC%A0%9C_261228_GraphRAG/output/after.html) |
| 감독 옆에 영화와 상만 있음 | 배우 8명이 바로 이어지고 송강호 5편이 가장 굵음 |

## 에이전트 구조

```mermaid
flowchart LR
    S([START]) --> U["understand<br/>질문 유형 · 인물 · 영화 찾기"]
    U --> R["retrieve<br/>관계를 따라 조회 (상한 30개)"]
    R -->|삼중항 있음| G["generate<br/>조회한 삼중항만으로 답"]
    R -->|비어 있음| N["no_evidence<br/>근거 없음이라고 답"]
    G --> E([END])
    N --> E
```

## 데모 화면

| 바꾼 뒤 그래프 | 바꾸기 전 그래프 | 근거가 없을 때 |
|---|---|---|
| ![바꾼 뒤](output/demo_after.png) | ![바꾸기 전](output/demo_before.png) | ![근거 없음](output/demo_no_evidence.png) |

## 평가 기준과 확인할 곳

| 기준 | 확인할 곳 |
|---|---|
| **엔드투엔드 구동 및 제출물의 완결성** — 질문을 넣으면 LangGraph가 조회부터 결과까지 실행되고 삼중항이나 경로가 보인다 | [app.py](app.py) · [agent.py](agent.py) · [화면 캡처](#데모-화면) · [웹 실행판](https://sorek-charlie.github.io/AIFFEL-Quest/%EA%B3%BC%EC%A0%9C_261228_GraphRAG/demo.html) · [REPORT.md](REPORT.md) |
| **스키마 변경의 타당성과 시각화 비교** — 바꿀 이유, 방법, 뺀 것의 대가, 같은 조건의 인터랙티브 비교, 개수 변화 | [REPORT 2절](REPORT.md#2-스키마-변경) · [REPORT 3절](REPORT.md#3-시각화-비교) · [전](https://sorek-charlie.github.io/AIFFEL-Quest/%EA%B3%BC%EC%A0%9C_261228_GraphRAG/output/before.html) · [후](https://sorek-charlie.github.io/AIFFEL-Quest/%EA%B3%BC%EC%A0%9C_261228_GraphRAG/output/after.html) |
| **확인 문항 점검과 원인 기록** — 기대 결과와 따라갈 관계를 적은 문항, 전후 판정, 틀린 원인 | [checks.csv](data/checks.csv) · [REPORT 5절](REPORT.md#5-확인-결과) |

## REPORT.md 여섯 항목

[1. 만든 것](REPORT.md#1-만든-것) · [2. 스키마 변경](REPORT.md#2-스키마-변경) · [3. 시각화 비교](REPORT.md#3-시각화-비교) · [4. 에이전트 구조](REPORT.md#4-에이전트-구조) · [5. 확인 결과](REPORT.md#5-확인-결과) · [6. 데모와 회고](REPORT.md#6-데모와-회고)

## 폴더 구조

```text
과제_261228_GraphRAG/
├── README.md            # 이 문서
├── REPORT.md            # 프로젝트 보고서
├── demo.html            # 웹 실행판 (이 파일 하나로 움직임)
├── data/
│   ├── checks.csv       # 확인 문항 9건
│   └── triples_gpt-5.6-luna.json   # 삼중항 3,037개
├── build_graph.py       # 스키마 변경을 적용해 그래프 만들기
├── visualize.py         # 바꾸기 전과 후 시각화
├── agent.py             # LangGraph 에이전트
├── evaluate.py          # 확인 문항과 조회 상한 실험
├── app.py               # Streamlit 데모 화면
├── output/              # 시각화 HTML, 화면 캡처, 결과 CSV
└── requirements.txt
```

## 내 컴퓨터에서 실행

```bash
pip install -r requirements.txt
streamlit run app.py       # LangGraph 데모 화면
python agent.py "송강호와 가장 많이 작업한 감독은?"
python build_graph.py && python visualize.py && python evaluate.py   # 결과 다시 만들기
```

## 한계

- 횟수는 **문서 80건 안에서** 센 값이라 실제 필모그래피와 다를 수 있습니다.
- 수상 관계를 뺐기 때문에 바꾼 뒤 그래프는 수상 질문에 답하지 못합니다(문항 8번).

## 출처

삼중항과 원문 문서: [88chacha/cinephile-agent-data](https://github.com/88chacha/cinephile-agent-data) (한국어 위키백과)
