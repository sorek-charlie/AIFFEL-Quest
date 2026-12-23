"""범주에 연결한 문서만 읽는 검색 도구(search_docs).

- 지원사업은 docs/grants/, 설비 기술은 docs/manual/, 지출은 docs/expense_codes.md만 읽는다.
- 문서는 '## ' 제목 단위의 부분(조항·장)으로 나누고, 질문과 겹치는 글자 조각이 많은 부분부터 돌려준다.
- 모델이 다른 폴더를 달라고 해도 범주에 정해진 폴더 밖은 읽지 않는다.
"""
import re
from functools import lru_cache

from .config import DOCS

SCOPES = {"지원사업": "grants", "설비 기술": "manual"}
# 줄임말과 흔한 다른 말 (문서 검색용). 조정용 평가셋을 읽고 정했고, holdout 문장은 보지 않았다.
SYNONYMS = {
    "역삼투": "RO", "RO": "역삼투", "바우처": "수출 바우처", "자부담": "기업이 부담",
    "몇퍼": "%", "마감": "신청 기간", "접수": "신청 기간", "언제까지": "마감",
    "생산수량": "생산수 유량", "배출량": "유량",
}


@lru_cache(maxsize=None)
def sections(scope: str):
    folder = DOCS / scope
    out = []
    for f in sorted(folder.glob("*.md")):
        text = f.read_text(encoding="utf-8")
        title = (re.search(r"^# (.+)$", text, re.M) or [None, f.stem])[1]
        for block in re.split(r"(?m)^## ", text)[1:]:
            head, _, body = block.partition("\n")
            lines = [l.strip()[2:].strip() for l in body.splitlines() if l.strip().startswith("- ")]
            out.append({"file": f"docs/{scope}/{f.name}", "doc": title.replace("(견본)", "").strip(),
                        "section": head.strip(), "lines": lines})
    return out


def _grams(s: str):
    s = re.sub(r"\s+", "", s.lower())
    return {s[i:i + 2] for i in range(len(s) - 1)}


def expand(query: str):
    extra = [v for k, v in SYNONYMS.items() if k.lower() in query.lower()]
    return query + " " + " ".join(extra)


def search_docs(query: str, category: str, k: int = 3):
    """범주의 폴더 안에서만 찾는다. [{file, doc, section, lines, score}]"""
    scope = SCOPES[category]
    q = _grams(expand(query))
    scored = []
    for s in sections(scope):
        body = _grams(" ".join(s["lines"]))
        head = _grams(s["doc"] + " " + s["section"])
        score = len(q & body) + 2 * len(q & head)
        scored.append(dict(s, score=score))
    scored.sort(key=lambda s: -s["score"])
    return [s for s in scored[:k] if s["score"] > 0]


def as_tool_text(found):
    if not found:
        return "찾은 부분 없음"
    parts = []
    for s in found:
        parts.append(f"파일: {s['file']}\n문서: {s['doc']}\n부분: §{s['section']}\n" + "\n".join(f"- {l}" for l in s["lines"]))
    return "\n\n".join(parts)


def expense_codes():
    return (DOCS / "expense_codes.md").read_text(encoding="utf-8")


ACCOUNTS = ["복리후생비", "접대비", "소모품비", "여비교통비", "수선비", "비품", "확인 필요"]
