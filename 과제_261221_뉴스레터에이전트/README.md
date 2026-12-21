# 📮 AI 취준생 브리핑 — 나만의 뉴스레터 에이전트

> **나는** AI·데이터 직무로 취업을 준비하는 부트캠프 수강생**에게** 국내외 AI 개발 생태계 소식(모델·도구 출시, 국내 기업의 AI 사업·채용·투자, 지원 사업)**을** 매일 아침 3~5건 보낸다. 독자는 이 소식을 보고 **이번 주에 공부할 기술과 관심 기업·지원할 프로그램을 정할 수 있다.**

## 🔗 바로 보기 (설치·다운로드 없이 브라우저에서 열림)

| 무엇 | 링크 |
|---|---|
| **발행된 뉴스레터 (최신호)** | **[sorek-charlie.github.io/…/site/index.html](https://sorek-charlie.github.io/AIFFEL-Quest/%EA%B3%BC%EC%A0%9C_261221_%EB%89%B4%EC%8A%A4%EB%A0%88%ED%84%B0%EC%97%90%EC%9D%B4%EC%A0%84%ED%8A%B8/site/index.html)** |
| 선별·검수 실행 기록 (점수, 탈락 사유, 검수 시도별 결과) | [site/runs/2026-12-21.html](https://sorek-charlie.github.io/AIFFEL-Quest/%EA%B3%BC%EC%A0%9C_261221_%EB%89%B4%EC%8A%A4%EB%A0%88%ED%84%B0%EC%97%90%EC%9D%B4%EC%A0%84%ED%8A%B8/site/runs/2026-12-21.html) |
| 2차 실행 기록 | [site/runs/2026-12-21_run2.html](https://sorek-charlie.github.io/AIFFEL-Quest/%EA%B3%BC%EC%A0%9C_261221_%EB%89%B4%EC%8A%A4%EB%A0%88%ED%84%B0%EC%97%90%EC%9D%B4%EC%A0%84%ED%8A%B8/site/runs/2026-12-21_run2.html) |
| 1차 실행 기록 (검수 3회 실패 → 건너뜀 사례) | [site/runs/2026-12-21_run1_strict-judge.html](https://sorek-charlie.github.io/AIFFEL-Quest/%EA%B3%BC%EC%A0%9C_261221_%EB%89%B4%EC%8A%A4%EB%A0%88%ED%84%B0%EC%97%90%EC%9D%B4%EC%A0%84%ED%8A%B8/site/runs/2026-12-21_run1_strict-judge.html) |
| 전체 구조도 (HTML) | [docs/architecture.html](https://sorek-charlie.github.io/AIFFEL-Quest/%EA%B3%BC%EC%A0%9C_261221_%EB%89%B4%EC%8A%A4%EB%A0%88%ED%84%B0%EC%97%90%EC%9D%B4%EC%A0%84%ED%8A%B8/docs/architecture.html) |
| RSS 구독 (새 호 알림) | [site/feed.xml](https://sorek-charlie.github.io/AIFFEL-Quest/%EA%B3%BC%EC%A0%9C_261221_%EB%89%B4%EC%8A%A4%EB%A0%88%ED%84%B0%EC%97%90%EC%9D%B4%EC%A0%84%ED%8A%B8/site/feed.xml) |
| GitHub Actions 실행 (클라우드에서 전체 파이프라인 1회 실행) | [actions/runs/50722340780](https://github.com/sorek-charlie/AIFFEL-Quest/actions/runs/50722340780) |
| **보고서** | **[REPORT.md](REPORT.md)** |

## 🗺️ 전체 구조

[![전체 구조도](docs/captures/00_architecture.png)](https://sorek-charlie.github.io/AIFFEL-Quest/%EA%B3%BC%EC%A0%9C_261221_%EB%89%B4%EC%8A%A4%EB%A0%88%ED%84%B0%EC%97%90%EC%9D%B4%EC%A0%84%ED%8A%B8/docs/architecture.html)

그림을 누르면 구조도 HTML이 브라우저에서 열립니다.

## 📸 발행 화면

[![발행된 뉴스레터](docs/captures/01_published_issue.png)](https://sorek-charlie.github.io/AIFFEL-Quest/%EA%B3%BC%EC%A0%9C_261221_%EB%89%B4%EC%8A%A4%EB%A0%88%ED%84%B0%EC%97%90%EC%9D%B4%EC%A0%84%ED%8A%B8/site/index.html)

## 📁 폴더

```
과제_261221_뉴스레터에이전트/
├── newsletter.py          # 뉴스레터 에이전트 전체 코드 (수집·예선·본선·요약·검수·발행)
├── requirements.txt       # 필요한 패키지
├── REPORT.md              # 프로젝트 보고서 (6개 항목)
├── .env.example           # 키·웹훅 주소 예시 (.env 는 저장소에 올리지 않음)
├── tests/                 # 검수 단위 테스트 + 경계 상황(0건·장애·예비 투입·웹훅·push) 테스트 22개
├── site/                  # 발행 채널 = GitHub Pages 웹 뉴스레터 (index, issues/, runs/, archive, feed.xml)
├── runs/<날짜>/            # 실행 기록: selection_log.json, verify_log.json, run_summary.json
└── docs/                  # 구조도(html·png), 화면 캡처
```

## ▶️ 실행

```powershell
pip install -r requirements.txt
copy .env.example .env          # OPENAI_API_KEY 등 채우기 (없어도 rules 모드로 끝까지 실행됨)
python newsletter.py                  # 전체 실행 → site/ 갱신
python newsletter.py --inject-fault   # 첫 요약에 틀린 내용을 넣어 검수가 걸러 내는지 시험
python newsletter.py --push           # 발행 후 git commit/push → GitHub Pages에 게시
python -m pytest -q tests             # 자동 테스트 22개 (검수·경계 상황)
```

LLM 백엔드는 `--llm auto`(기본)일 때 **OpenAI API → Claude Code CLI(`claude -p`) → rules(LLM 없이 규칙 기반)** 순으로 쓸 수 있는 것을 고릅니다. 이번 제출본은 OpenAI 키가 사용 한도(429)에 걸려 Claude Code CLI(본선 haiku, 요약·검수 sonnet)로 실행했습니다.
