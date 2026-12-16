---
name: motion-scene
description: 원고 문단을 소렉스튜디오 장면 명세 JSON으로 바꾸는 매뉴얼. 모션 장면을 만들거나 고칠 때 읽는다.
---

# 장면 명세 형식

```json
{
  "title": "수십-개-오픈소스를-써-봄",
  "layout": "cards | flow | grid | compare | stack | browser",
  "icons": ["doc", "mail", "chart"],
  "count": 4,
  "highlight": 2,
  "keyword": "서브에이전트 활용",
  "zoom": "in | out | pan",
  "note": "왜 이 연출인지 한 줄"
}
```

- title: 원고의 실제 행동을 드러내는 짧은 제목(공백→하이픈, 20자 이내). 화면에는 표시되지 않고 파일명에만 쓴다.
- layout 고르는 법
  - 여러 개를 나열 → cards / 하나씩 쌓임 → stack
  - 순서·과정·흐름 → flow / 많은 항목 중 일부 선택 → grid
  - 비교(있음/없음, 전/후) → compare / 도구·화면 시연 → browser
- icons: doc, mail, chart, clock, server, user, folder, terminal, github, gear, image, check, cloud, db, bolt, search 중에서 고른다.
- count: 3~12. highlight: 강조할 항목 순번(0부터) 또는 -1.
- keyword: 흑백 인포그래픽에서만 화면에 표시. 다른 스타일은 무시된다.
- zoom: 장면마다 반드시 하나(공감각 요소).

# 연출 원칙 (편집 기억에서 승격된 규칙)
- 같은 의미를 반복하지 않는다. 앞 장면과 layout이 연속 세 번 같으면 바꾼다.
- 원화면에 없는 이해를 보탤 때만 B-roll을 쓴다.
- 1.5초 안에 반드시 새로운 움직임이 나타나야 한다(렌더러가 자동 배치, 검증기가 확인).

# 말을 이미지로 (이미지 DB · Codex)
- 사물·장소·상품·사람처럼 보여 주면 바로 이해되는 장면은 `"useImages": true`, 추상 개념·흐름도는 false.
- `"imageQuery"`: 이미지 DB 검색용 한국어 키워드 2~4개. DB 폴더 이름(서버·데이터센터, 반도체·칩, 창고·물류 …)의 낱말을 쓰면 잘 찾는다.
- `"imagePrompt"`: DB에 맞는 이미지가 없을 때 Codex가 그릴 영어 설명 한 문장. 글자·로고가 없는 장면으로.
- 사진을 크게 보여 줄 장면은 `layout: "photo"`(켄 번즈 줌 사진 + 보조 카드 3장).
- 한 영상 안에서 같은 이미지를 반복하지 않는다(오케스트레이터가 자동으로 제외).
