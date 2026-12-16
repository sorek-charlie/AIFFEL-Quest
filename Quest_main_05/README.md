# 소렉스튜디오

**소렉스튜디오**는 원고를 붙여 넣으면 장면별 모션그래픽 영상을 만들어 주는 로컬 대시보드 에이전트입니다.
에이전트가 장면을 나누고(기획) → 장면별 모션을 만들고(담당) → 스크립트로 검증한 뒤(검증, 재시도 상한 2회) → 장면별 폴더에 저장합니다.

## 제출 문서
| 문서 | 내용 |
|---|---|
| [PRD.md](PRD.md) | 문제 정의 · 타겟 유저 · 워크플로(에이전트 판단 / 도구 처리) · 도구 계획과 권한 · 사람 개입 지점 · 수용 기준 · MVP · 화면 |
| [docs/소렉스튜디오_구성도.html (바로 보기)](https://htmlpreview.github.io/?https://github.com/sorek-charlie/AIFFEL-Quest/blob/main/Quest_main_05/docs/%EC%86%8C%EB%A0%89%EC%8A%A4%ED%8A%9C%EB%94%94%EC%98%A4_%EA%B5%AC%EC%84%B1%EB%8F%84.html) | 한 장 구성도: 에이전트 · 하네스 흐름(오케스트레이터 → 생성 담당 → 렌더러 → 검증자 → 저장), 수정 요청 루프, 편집 기억, 에이전트 5부품, 결정적 vs 비결정적 |
| [docs/평가결과.md](docs/평가결과.md) | 대표 시나리오 6개의 완료율 · 검증 통과율 · 시간 · 토큰/비용, 실패 사례 (`npm run eval`) |
| [docs/배포안내.md](docs/배포안내.md) | 실행 모드 4종(local · tunnel · api · demo), 공개 모드에서 막는 것, 배포 순서, 실행 파일 |
| 배포 · 바로 실행 (다운로드 없음) | 브라우저에서 바로 열립니다: **[https://sorek-studio-sorex-studio-onrender-com.onrender.com](https://sorek-studio-sorex-studio-onrender-com.onrender.com/)** — 로컬 엔진 · 사진 → 그림만 돌아가는 상시 공개판(비용 없음, 15분 동안 접속이 없으면 잠들었다가 첫 접속 때 약 1분 뒤 깨어남). 배포 서버 수용 기준 재확인: [docs/평가결과_배포.md](docs/평가결과_배포.md) — 6/6 완료, 검증 100% |
| 배포 (Claude 엔진 시연) | 이 PC를 터널로 잠시 공개합니다: `npm run tunnel` → 창에 나오는 `https://….trycloudflare.com` 주소 + 접속 암호. Claude 구독 범위에서 돌고, PC가 켜져 있는 동안만 열립니다 |
| 실행 파일 · PC용 다운로드 | [Quest_main_05 폴더째 받기(zip)](https://download-directory.github.io/?url=https://github.com/sorek-charlie/AIFFEL-Quest/tree/main/Quest_main_05) → 압축을 푼 폴더 안에서 `SorexStudio.exe` 더블클릭 → 서버가 켜지고 브라우저가 열립니다(Windows, Node.js 설치 불필요). exe만 따로 받으면 옆의 `server.js`를 찾지 못해 실행되지 않습니다 |

## 구성도
[![소렉스튜디오 — 에이전트 · 하네스 구성도](docs/captures/00_구성도.png)](https://htmlpreview.github.io/?https://github.com/sorek-charlie/AIFFEL-Quest/blob/main/Quest_main_05/docs/%EC%86%8C%EB%A0%89%EC%8A%A4%ED%8A%9C%EB%94%94%EC%98%A4_%EA%B5%AC%EC%84%B1%EB%8F%84.html)

그림을 누르면 구성도 HTML(`docs/소렉스튜디오_구성도.html`)이 브라우저에서 바로 열립니다.

## 화면 캡처
| | |
|---|---|
| ![대시보드](docs/captures/01_dashboard.png) 대시보드 | ![새 영상](docs/captures/02_new_video.png) 새 영상 만들기 |
| ![영상 상세](docs/captures/03_video_detail.png) 영상 상세: 장면 목록 · 플레이어 · 확정/수정 | ![작업](docs/captures/04_jobs_metrics.png) 작업: 단계별 시간 · 도구 호출 · 토큰/비용 · 로그 |
| ![사진 → 그림](docs/captures/05_photo_to_art.png) 사진 → 그림 (예시 사진: 이미지 DB의 CC BY 사진, 출처는 imagedb/CREDITS.md) | ![접속 암호](docs/captures/06_public_login.png) 공개 모드 접속 암호 |

캡처는 로컬 엔진으로 만든 결과입니다. Claude · Codex 엔진의 결과 캡처는 아직 넣지 않았습니다.

## 실행
```powershell
cd 스튜디오웹앱      # 이 README가 있는 폴더
npm start
```
브라우저에서 `http://localhost:4545` 를 엽니다(앱을 켠 PC 안에서만 열리는 주소). (Node.js 18 이상, 추가 설치 없음. '사진 → 그림'만 Python 3 + numpy · Pillow 필요, OpenCV가 있으면 유화 품질이 더 좋아짐)

- 실행 엔진 **Claude Code**: 설치·로그인된 `claude` 명령을 `claude -p`(텍스트 모드)로 호출해 장면 명세를 만듭니다.
- 실행 엔진 **Codex**: `codex exec`(읽기 전용, 도구 없이 최종 답만)로 장면 명세를 씁니다. 모델은 설정의 'Codex 모델'(비우면 codex 기본값). 수정 요청도 그 영상을 만든 엔진이 처리합니다.
- 실행 엔진 **로컬 엔진**: Claude 없이 규칙 기반으로 바로 만듭니다(오프라인·무료). Claude 호출이 실패해도 자동으로 이쪽으로 넘어갑니다.

## 화면 메뉴
| 메뉴 | 하는 일 |
|---|---|
| 대시보드 | 오늘의 작업대: 지금 진행 중인 요청(실시간), 최근 영상 카드(확정·검토·수정 진행 막대) |
| 기획 | 기획 바구니: 의도·입력·출력·제약으로 아이디어 저장 → 새 영상으로 보내기 |
| 영상 | 최근 묶음(스타일 변형), 검색·날짜·정렬·보관 필터, 주제 폴더(이름 바꾸기·삭제·추가), 주제 변경 |
| 오늘 만든 영상 | 오늘 날짜 영상 모음 |
| 새 영상 만들기 | 작업 방식·제목·스타일 5종(복수 선택=스타일별 동시 제작)·주제·위치 %·원고·모션그래픽 가이드·추가 지시 / 실행 엔진·모델·원고 길이 예상·키워드·용도·강조·씬 길이 |
| 영상 상세 | 요청 내용, 클립 보드·원고·레퍼런스·메타·검증·README 탭, 영상 안 위치 타임라인, 장면 목록, 플레이어(0.5~2×, 1프레임 이동, 반복, 처음), 확정/검토중/수정, 메모, AI에게 이 클립 수정 요청, Finder에서 보기(윈도우는 탐색기), 원본 다운로드, 코드 되돌리기 |
| 썸네일 | 영상별 대표 장면 고르기 |
| 작업 | 작업 큐, 단계별 로그, 취소 |
| 스타일 · 기법 | 스타일 5종 × 연출 기법 6종 미리보기, 검증 룰 |
| 이력 | 모션·PPT(유사 포맷별/파일별/전체 장면, 전체 보기 뷰어, 삭제한 항목 되살리기), 흐름과 분포, 브랜드·소재, 제작 기록, 기획 바구니, 맥락 학습 |
| 편집 기억 | 수정 요청이 규칙으로 쌓이는 메모리(complete / in-progress / incomplete, 버전). 다음 생성 때 프롬프트에 자동 포함 |
| 사진 → 그림 | 사진 한 장 → 스케치 · 스케치+파스텔 · 스케치+유화. 결과마다 자동 검증, 내려받기, 이미지 DB에 넣기 |
| 설정 | 기본 엔진·모델·claude 경로·발화 속도(자/초)·재시도 상한 |

## 에이전트 구조 (5부품)
- **CLAUDE.md** — 의도·입력·출력·제약과 규칙
- **스킬** — `.claude/skills/motion-scene/SKILL.md` (장면 명세 매뉴얼, 프롬프트에 포함)
- **서브에이전트** — `.claude/agents/scene-writer.md`(담당), `scene-verifier.md`(검증)
- **검증 룰** — `agent/verify.js`: 줌 1개 이상, 1.5초 이상 멈춤 금지, 장면 번호 금지, 세이프 존 6%, 키워드 ≥ 28px, 길이 2.5~14초
- **편집 기억** — `data/memory.json`

## 결과물 위치
`projects/<날짜>_<MMDD>-<제목>-<스타일>/`
- `scenes/NN_분-초_제목.html` — 1920×1080 장면 클립(브라우저에서 바로 재생, 화면 녹화로 mp4 변환)
- `원고.txt`, `meta.json`, `versions/`(수정 전 버전), `credits.txt`(쓴 사진 출처)

## 말을 이미지로 — 이미지 DB와 Codex
- `imagedb/<주제 폴더>/` — 25개 주제 폴더(서버·데이터센터, 회의·팀워크, 돈·비용 …)에 약 1000장. 목록과 출처는 `imagedb/index.json`, 사람이 읽는 출처 목록은 `imagedb/CREDITS.md`.
- GitHub 저장소에 약 1000장 전체가 들어 있습니다. 새로 모으거나 늘리려면 아래 수집 명령을 씁니다.
- 수집: `python tools/collect_images.py --per 40` (Openverse, **CC0 · 퍼블릭 도메인 · CC BY만**, 상업 이용 가능). 이어받기가 되므로 다시 실행해도 이미 받은 것은 건너뜁니다.
- 새 영상 만들기에서 "이미지 DB에서 원고에 맞는 이미지 찾아 넣기"를 켜면, Claude가 장면마다 `imageQuery`(검색어)와 `imagePrompt`(생성 프롬프트)를 쓰고, 코드가 DB에서 맞는 사진을 찾아 장면에 넣습니다.
- "맞는 이미지가 없으면 Codex로 새 이미지 생성"을 켜면, DB에 맞는 사진이 없을 때 `codex exec`(Codex CLI, ChatGPT 로그인 필요)가 그림을 만들어 `imagedb/Codex생성/`에 넣고 다음부터 재사용합니다. 한 장에 약 1분.
- 사이드바 **이미지 DB** 화면에서 폴더별 보기, 검색, 라이선스 확인, DB에서 빼기, Codex로 직접 생성이 됩니다.
- 영상 폴더의 `credits.txt`에 그 영상에 쓴 사진의 작성자·라이선스·원본 주소가 저장됩니다. **CC BY 사진을 쓴 영상은 이 내용을 유튜브 설명란에 붙여 넣으세요.**

## 사진 → 그림 (스케치 · 스케치+파스텔 · 스케치+유화)
사진 한 장에서 그림 세 가지를 뽑습니다. 이 컴퓨터에서만 처리하고(외부 전송 없음), 같은 사진이면 언제나 같은 결과가 나옵니다. 사진 1장(1600px)에 약 2초.

| 스타일 | 결과 | 처리 |
|---|---|---|
| 스케치 `sketch` | 흰 종이 위 연필 선 | 잡티 제거 → 색 닷지(회색조 ÷ 반전 블러) → 중간 톤 강조 → 종이 결 |
| 스케치 + 파스텔 `sketch_pastel` | 연필 선 + 밝고 부드러운 분필 채색 | 경계 보존 평활화 → 채도↓ 명도↑ (어두운 잡티는 무채색) → 분필 결 → 연필 선 70% 곱하기 |
| 스케치 + 유화 `sketch_oil` | 붓 자국 유화 + 연한 스케치 선 | OpenCV 유화 필터(없으면 쿠와하라 필터) → 채도↑ → 붓 요철 → 캔버스 결 → 스케치 선 45% |

쓰는 곳 세 군데 — 모두 같은 엔진(`tools/artify.py`)과 같은 모듈(`agent/art.js`)을 씁니다.
1. **웹앱** 사이드바 **사진 → 그림**: 끌어다 놓기 → 스타일·크기 선택 → 작업 큐에서 실행(작업 화면에 로그) → 결과 비교 · 확대 · 내려받기 · **이미지 DB에 넣기**(`imagedb/사진변환/`, 영상 장면에 자동 검색됨)
2. **MCP 서버** `photo-art` (`.mcp.json`에 등록, 이 폴더에서 `claude` 실행 → `/mcp`로 확인)
   - `photo_to_art { image_path, styles?, name?, max_side? }` → `{ id, folder, status, ms, outputs[{ style, ok, path, url, ms, failedChecks }] }`
   - `list_art { limit? }` → 최근 결과 목록 (읽기 전용)
   - 권한: 입력 사진은 읽기만(사본을 만듦), 쓰기는 `art/` 안에서만, 3분 시간 제한
3. **명령줄** `python tools/artify.py --input 사진.jpg --out art/이름 --styles sketch,sketch_pastel,sketch_oil --max 1600`

자동 검증(결과마다): 크기 일치 · 빈 그림 아님(명암 표준편차 > 8) · 원본과 달라짐(평균 차이 > 6) · 스케치는 흰 바탕·무채색 · 파스텔/유화는 색이 남아 있음. 하나라도 걸리면 '검증 경고'로 표시합니다.
Claude Code용 매뉴얼은 스킬 `.claude/skills/photo-art/SKILL.md`에 있습니다.

## 폴더 구조
```
스튜디오웹앱/
├─ server.js                  로컬 HTTP 서버 + REST API (/api/*), 정적 파일 (/, /projects/, /imagedb/, /art/)
├─ package.json               npm start · npm run verify
├─ CLAUDE.md                  에이전트 지침 (의도 · 입력 · 출력 · 제약 · 규칙)
├─ README.md                  이 문서
├─ .mcp.json                  MCP 서버 등록 (photo-art)
├─ .claude/
│  ├─ agents/                 scene-writer.md (생성 담당) · scene-verifier.md (검증 담당)
│  └─ skills/
│     ├─ motion-scene/        장면 명세 작성 매뉴얼
│     └─ photo-art/           사진 → 그림 매뉴얼
├─ agent/                     에이전트 계층 (Node)
│  ├─ pipeline.js             작업 큐 · 오케스트레이션 (create · revise · image · art)
│  ├─ render.js               장면 명세 → HTML 모션
│  ├─ verify.js               장면 검증 6규칙
│  ├─ imagedb.js              이미지 DB 검색 · Codex 생성 · 로컬 파일 등록
│  ├─ art.js                  사진 → 그림: 결과 폴더 · 엔진 실행 · 목록 (웹 · MCP 공용)
│  ├─ accounts.js             엔진 계정별 로그인 폴더 (계정 이메일은 data/settings.local.json 에만 저장 — 업로드 제외)
│  └─ db.js                   data/*.json 저장소
├─ mcp/
│  └─ photo-art-server.js     MCP 서버 (stdio, 의존성 없음)
├─ tools/                     명령줄 도구
│  ├─ artify.py               사진 → 그림 엔진 (Python · numpy · Pillow · OpenCV 선택)
│  ├─ collect_images.py       Openverse 사진 수집 (CC0 · PD · CC BY)
│  └─ build_diagram_pdf.js    구성도 HTML → A4 가로 PDF
├─ public/                    프런트엔드 (index.html · app.js · app.css · 구성도*.html)
├─ data/                      상태 (videos · jobs · memory · ideas · settings …)
├─ projects/<날짜_제목-스타일>/  영상 결과 (scenes · versions · meta.json · 원고.txt · credits.txt)
├─ art/<날짜_이름>/            사진 → 그림 결과 (original.* · sketch.jpg · sketch_pastel.jpg · sketch_oil.jpg · meta.json)
├─ imagedb/<주제>/             이미지 DB (index.json · CREDITS.md · 사진변환/ · Codex생성/)
└─ docs/                      제출 문서 (소렉스튜디오_구성도.html 한 장 구성도 · 평가결과 · 배포안내)
```

## 구현 메모
- mp4 렌더러 대신, 추가 설치 없이 돌아가도록 장면을 **HTML/CSS 애니메이션**으로 만듭니다.
- 쇼츠 9:16, 새 3D 아이콘 생성은 요청으로 기록만 합니다.

## 실행 모드 · 평가 · 실행 파일
- 실행 모드: `npm start`(local) · `npm run tunnel`(이 PC를 터널로 공개) · `npm run start:api` · `npm run start:demo`. 공개 모드는 접속 암호(`.env`의 `STUDIO_PASSWORD`)가 필요하고 설정 변경 · 계정 · 폴더 열기 · Codex 이미지 · 삭제를 막습니다. 자세한 내용은 [docs/배포안내.md](docs/배포안내.md).
- API 키 · 암호 관리: `.env.example`을 복사해 `.env`에 적습니다. `.env`와 `data/settings.local.json`(계정 이메일)은 GitHub에 올라가지 않습니다. 업로드 전에 `npm run github:check`가 이메일 · 키 · 사용자 경로를 검사합니다.
- 관찰: 작업 화면에 단계별 시간 · 도구 호출 · 모델 호출 · 토큰 · 비용이 나옵니다. 기록하지 못한 값은 "알 수 없음"으로 표시합니다. 모델 호출이 실패해 로컬 엔진으로 넘어가면 "로컬 엔진 대체"로 표시합니다.
- 재개: 서버가 꺼질 때 실행 중이던 작업은 다시 켤 때 이어서 실행합니다(2회까지).
- 평가: `npm run eval`(로컬 엔진) · `node tools/eval.js --engines local,claude --no-skill`(엔진 · 스킬 유무 비교).
- 실행 파일: `npm run build:exe` → `SorexStudio.exe`(더블클릭하면 서버를 켜고 브라우저를 엽니다). 저장소에도 들어 있으며, 폴더째 받아야 실행됩니다.
