"""특허 말뭉치: 불러오기, BM25 검색, 부분 읽기, 근거 문장과 숫자 대조."""
import json
import math
import re
from collections import Counter
from functools import lru_cache

from config import DATA, SECTION_CHARS

SECTIONS = {
    "conditions": "운전 조건 숫자가 들어 있는 문장",
    "claims": "청구항",
    "effects": "발명의 효과",
    "solution": "과제의 해결 수단",
    "embodiment": "실시예",
    "drawings": "도면의 간단한 설명",
    "field": "기술분야",
    "problem": "해결하려는 과제",
    "abstract": "요약",
}

_WS = re.compile(r"\s+")
_PUNCT = re.compile(r"[\s\u200b'\"“”‘’`·•,.;:()\[\]{}<>〈〉《》「」『』~∼\-–—_/]")


def norm(s: str) -> str:
    """대조용: 공백·문장부호를 빼고 소문자로."""
    return _PUNCT.sub("", (s or "")).lower()


def tokens(s: str) -> list[str]:
    s = (s or "").lower()
    out = []
    for w in re.findall(r"[a-z0-9]+(?:[-/.][a-z0-9]+)*|[가-힣]+", s):
        if re.match(r"[가-힣]", w):
            out += [w[i:i + 2] for i in range(len(w) - 1)] or [w]
        else:
            out.append(w)
    return out


class Corpus:
    def __init__(self, path=DATA / "corpus.jsonl"):
        self.docs = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]
        self.by_id = {d["id"]: d for d in self.docs}
        self._norm = {}
        self._index()

    # ── BM25 ────────────────────────────────────────────────
    def _index(self, k1=1.4, b=0.75):
        self.k1, self.b = k1, b
        self.tf, self.len = [], []
        df = Counter()
        for d in self.docs:
            text = " ".join([d["title"]] * 3 + [d["abstract"], d["claims"][:4000], d.get("field", "")[:800], " ".join(d["ipc"])])
            c = Counter(tokens(text))
            self.tf.append(c); self.len.append(sum(c.values())); df.update(c.keys())
        n = len(self.docs)
        self.avg = sum(self.len) / n
        self.idf = {t: math.log(1 + (n - f + .5) / (f + .5)) for t, f in df.items()}

    def search(self, query: str, k: int = 15, exclude=()) -> list[tuple[str, float]]:
        q = Counter(tokens(query))
        scores = []
        for i, d in enumerate(self.docs):
            if d["id"] in exclude:
                continue
            tf, L, s = self.tf[i], self.len[i], 0.0
            for t in q:
                f = tf.get(t)
                if f:
                    s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * L / self.avg))
            if s > 0:
                scores.append((s, d["id"]))
        scores.sort(reverse=True)
        return [(i, round(s, 2)) for s, i in scores[:k]]

    # ── 읽기 ─────────────────────────────────────────────────
    def line(self, pid: str, n=90) -> str:
        d = self.by_id[pid]
        ab = _WS.sub(" ", d["abstract"])[:n]
        return f"{pid} | {d['title']} | {', '.join(d['ipc'][:3])} | {ab}…"

    def section(self, pid: str, name: str, limit: int = SECTION_CHARS) -> str:
        d = self.by_id.get(pid)
        if not d:
            return "(없는 특허 번호)"
        if name == "conditions":
            text = "\n".join(f"- {s}" for s in d["conditions"]) or "(운전 조건 숫자 문장이 없음)"
        else:
            text = d.get(name) or f"({SECTIONS.get(name, name)} 부분이 없음)"
        text = text.strip()
        return text[:limit] + ("…(이하 생략)" if len(text) > limit else "")

    # ── 대조 ─────────────────────────────────────────────────
    def _n(self, pid):
        if pid not in self._norm:
            d = self.by_id[pid]
            self._norm[pid] = norm(d["text"] + d["abstract"])
        return self._norm[pid]

    def quote_ok(self, pid: str, quote: str) -> bool:
        if pid not in self.by_id or not quote:
            return False
        q = norm(re.sub(r"…|\(이하 생략\)", "", quote))
        return len(q) >= 8 and q in self._n(pid)

    def number_ok(self, pid: str, value: str) -> bool | None:
        """값에 숫자가 있으면 그 숫자가 모두 원문에 있는지. 숫자가 없으면 None."""
        nums = re.findall(r"\d+(?:\.\d+)?", value or "")
        if not nums or pid not in self.by_id:
            return None
        t = self._n(pid)
        return all(n.replace(".", "") in t if "." in n else n in t for n in nums)


@lru_cache(maxsize=1)
def get_corpus() -> Corpus:
    return Corpus()
