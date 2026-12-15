# 소렉스튜디오 (로컬 모션 스튜디오 에이전트)

원고를 붙여 넣으면 장면별 모션(HTML 애니메이션 클립)을 만들고, 검증하고, 장면별 폴더에 저장하는 로컬 대시보드 에이전트.
실행: `npm start` → http://localhost:4545

## 의도 · 입력 · 출력 · 제약 (기획서 4요소)
- 의도: 유튜브 영상용 B-roll 모션을 원고만으로 반복 제작하고, 쌓이는 편집 기억으로 품질을 올린다.
- 입력: 원고(문단 = 장면 경계), 제목, 스타일(흑백 인포그래픽·파스텔·다크·아이코닉·퍼플릭), 위치 %, 추가 지시.
- 출력: `projects/<날짜_제목-스타일>/scenes/NN_타임코드_제목.html` 장면 클립 + `meta.json` + `원고.txt`.
- 제약 (검증 룰, `agent/verify.js`가 기계적으로 검사):
  - 장면 하나에 줌인·줌아웃(공감각 요소)이 반드시 1개 이상.
  - 화면이 1.5초 이상 멈춰 있으면 안 된다(새 움직임 간격 ≤ 1.5초).
  - 화면에 장면 번호를 넣지 않는다. 텍스트는 '맥북 UI 표시 키워드'만, 흑백 인포그래픽에서만.
  - 모든 요소는 세이프 존(가장자리 6%) 안. 키워드 글자 크기 ≥ 28px.
  - 장면 길이 2.5~14초.
  - 검증 실패 시 생성 단계로 되돌린다. 재시도 상한 2회, 넘으면 경고와 함께 저장.

## 구조
- `server.js` — 로컬 HTTP 서버 + REST API (의존성 없음, Node 18+).
- `agent/pipeline.js` — 오케스트레이터: 기획(장면 분할) → 생성(Claude Code · Codex 또는 로컬 엔진) → 검증 → 저장.
- `agent/render.js` — 장면 명세(JSON) → HTML 모션 렌더러(스타일 5종, 레이아웃 6종).
- `agent/verify.js` — 검증 룰(통과/실패 스크립트).
- `data/*.json` — 영상·작업·편집 기억·주제·기획 바구니·설정 저장소.
- `agent/imagedb.js` + `imagedb/` — 말을 이미지로: 주제별 폴더 이미지 DB(약 1000장, `index.json`에 출처·라이선스). 없으면 Codex CLI 이미지 생성으로 추가.
- `agent/accounts.js` — 엔진 계정(설정 화면에서 등록, `data/settings.local.json`에만 저장 — 업로드 제외). 계정마다 전용 로그인 폴더(`~/.sorex-studio/accounts/…`)를 두고 `CLAUDE_CONFIG_DIR`·`CODEX_HOME`을 바꿔 실행. 영상·작업 기록에는 이메일 대신 계정 id(`acc_…`)만 남긴다. 이메일·요금제만 읽고 토큰은 다루지 않는다.
- `agent/deploy.js` — 실행 모드(local · tunnel · api · demo). 공개 모드에서는 접속 암호, 기능 차단(설정·계정·폴더 열기·Codex 이미지·삭제), 하루 모델 호출 한도를 코드로 강제한다. 자세한 내용은 `docs/배포안내.md`.
- 관찰: 작업마다 `job.metrics`에 단계별 시간 · 도구 호출 · 모델 호출 · 토큰/비용을 남긴다. 기록하지 못한 값은 0이 아니라 null("알 수 없음").
- 재개: 서버가 꺼질 때 실행 중이던 작업은 다시 켤 때 대기열로 돌아간다(2회까지, Codex 이미지 작업 제외).
- `tools/eval.js` + `tools/eval_scenarios.json` — 대표 시나리오 평가(`npm run eval` → `docs/평가결과.md`).
- `tools/collect_images.py` — Openverse에서 CC0·퍼블릭 도메인·CC BY 이미지만 수집.
- 사진 → 그림 (스케치 · 스케치+파스텔 · 스케치+유화):
  - `tools/artify.py` — 엔진 (Python, 로컬·결정적, 결과마다 자동 검증).
  - `agent/art.js` — 결과 폴더 `art/<날짜_이름>/` 만들기 · 엔진 실행 · 목록. 웹앱과 MCP 서버가 함께 쓴다. 목록의 기준은 각 폴더의 `meta.json`.
  - `mcp/photo-art-server.js` + `.mcp.json` — MCP 도구 `photo_to_art`, `list_art`.
  - `.claude/skills/photo-art/SKILL.md` — 사용 매뉴얼. 웹 화면은 `#/art`, 작업 큐 type `art`.
- `.claude/agents/` — 장면 작성자(scene-writer) · 검증자(scene-verifier) 정의.
- `.claude/skills/motion-scene/SKILL.md` — 장면 명세 작성 매뉴얼.

## 규칙
- 편집 기억(`data/memory.json`)의 규칙은 모든 생성·수정 프롬프트에 함께 넣는다.
- 사용자가 지운 클립·속도 편집은 되돌리지 않는다. 이전 버전은 `versions/`에 보관하고 '코드 되돌리기'로만 복구한다.
- 이미지 DB에는 상업 이용 가능한 라이선스만 넣는다. CC BY 이미지를 쓴 영상은 `credits.txt`의 출처를 설명란에 표기한다.
- 이미지 생성은 Codex(`codex exec`, 이미지 생성 도구)가 맡는다. 클로드는 장면 명세와 imagePrompt만 쓴다.
- 비용이 들고 파일을 만드는 Codex 이미지 생성은 실행 전에 사람의 확인을 받는다(확인 없는 요청은 서버가 실행하지 않는다).
- 계정 이메일·API 키·접속 암호는 코드와 기록 파일에 적지 않는다(`.env`, `data/settings.local.json`에만).
- 외부로 아무것도 보내지 않는다(이미지 수집·Codex 호출 제외). 모든 결과는 이 폴더 안에 저장한다.
- 사진 → 그림은 원본 사진을 바꾸지 않고 사본을 `art/` 안에만 만든다. 엔진이 실패하면 다른 방법(AI 생성 등)으로 몰래 대신 만들지 않고 실패를 그대로 알린다.
- MCP 서버(`mcp/`)와 `agent/art.js`는 표준 출력에 로그를 쓰지 않는다(stdio 프로토콜 전용). 로그는 표준 오류로.
