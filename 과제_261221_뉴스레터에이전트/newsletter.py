#!/usr/bin/env python3
"""AI 취준생 브리핑 — 나만의 뉴스레터 에이전트 (한 파일 버전)

나는 AI·데이터 직무로 취업을 준비하는 부트캠프 수강생에게
국내외 AI 개발 생태계 소식(모델·도구 출시, 국내 기업의 AI 사업·채용·투자, 정부 지원 사업)을
매일 아침 3~5건 보낸다. 독자는 이 소식을 보고 이번 주에 공부할 기술과
관심 기업·지원할 프로그램을 정할 수 있다.

파이프라인 (노드 6개)
  1) collect     : 4개 소스(GeekNews Atom, 전자신문 RSS, ZDNet Korea RSS, Hacker News API)에서 수집
  2) preselect   : 예선 — 키워드·최신성 규칙 점수로 후보를 줄인다 (모든 탈락 사유 기록)
  3) judge       : 본선 — LLM이 한 건씩 루브릭 점수(관련성·실행가능성·신뢰도)를 매기고 3~5건 선택
  4) summarize   : RSS 요약을 근거로 요약 + 인사이트. 근거가 부족하면 robots.txt 확인 후 원문(trafilatura)을 근거에 추가
  5) verify      : 코드 검수(근거 문장 원문 일치, 숫자 대조) + LLM 검수(근거에 없는 내용·과장) → 실패 시 최대 2회 재작성, 그래도 실패면 건너뛰고 예비 후보로 대체
  6) publish     : 웹 뉴스레터(GitHub Pages) + RSS 피드 발행, 웹훅(Discord/Slack) 주소가 있으면 함께 발송

실행
  python newsletter.py                 # 전체 실행 (site/ 갱신, git push는 하지 않음)
  python newsletter.py --push          # 발행 후 git commit/push → GitHub Pages에 게시
  python newsletter.py --inject-fault  # 일부러 틀린 요약을 넣어 검수가 걸러 내는지 시험
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import html
import json
import logging
import os
import re
import subprocess
import sys
import time
import urllib.robotparser
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime, parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlparse

import requests

ROOT = Path(__file__).resolve().parent
KST = timezone(timedelta(hours=9))
UA = "Mozilla/5.0 (compatible; AIJobBriefingBot/1.0; newsletter homework)"
TIMEOUT = 15

# ---------------------------------------------------------------- 설정
READER = (
    "AI·데이터 직무로 취업을 준비하는 부트캠프 수강생(파이썬·딥러닝 기초를 배웠고 신입/주니어 지원 예정)"
)
CRITERIA = """중요한 소식(채택) 기준:
 (1) 관련성: AI/데이터 개발자가 쓰는 모델·도구·플랫폼, 국내 기업의 AI 사업·채용·투자, AI 인재·교육·지원 사업에 관한 소식인가?
 (2) 실행가능성: 독자가 이번 주에 무언가(공부할 기술 선택, 직접 써 보기, 기업 조사, 지원·신청)를 할 수 있게 하는가?
 (3) 신뢰도: 구체적인 사실(누가, 무엇을, 언제, 수치)이 근거에 있는가? 홍보성·의견 위주·루머는 낮게.
중요하지 않은 소식(탈락): AI와 무관한 일반 IT·정치·연예, 주가 등락만 다룬 기사, 행사 사진 기사, 해외 규제처럼 독자가 당장 할 일이 없는 소식."""

SOURCES = [
    {"id": "geeknews", "name": "GeekNews", "kind": "atom", "url": "https://news.hada.io/rss/news",
     "role": "개발자 커뮤니티 큐레이션 (도구·오픈소스 소식이 가장 빨리 올라옴)"},
    {"id": "etnews", "name": "전자신문", "kind": "rss", "url": "https://rss.etnews.com/Section901.xml",
     "role": "국내 IT 산업 취재 (기업·정책·지원사업)"},
    {"id": "zdnet", "name": "ZDNet Korea", "kind": "rss", "url": "https://feeds.feedburner.com/zdkorea",
     "role": "국내 IT 산업 취재 (기업 AI 사업·클라우드)"},
    {"id": "hn", "name": "Hacker News", "kind": "hn_api",
     "url": "https://hn.algolia.com/api/v1/search?tags=front_page&hitsPerPage=40",
     "role": "해외 개발자 커뮤니티 (글로벌 도구·모델 반응)"},
]

# 예선 키워드 가중치 (제목 2배, 요약 1배)
KEYWORDS = {
    3: ["AI", "인공지능", "LLM", "생성형", "에이전트", "agent", "GPT", "Claude", "Gemini", "모델", "model",
        "오픈소스", "open source", "open-source", "채용", "인재", "개발자", "신입", "부트캠프", "교육",
        "지원사업", "공모", "해커톤", "데이터"],
    2: ["GPU", "클라우드", "cloud", "파이썬", "Python", "API", "출시", "공개", "release", "launch",
        "투자", "스타트업", "startup", "플랫폼", "RAG", "추론", "학습", "fine-tun", "benchmark", "벤치마크",
        "MCP", "코딩", "coding", "PyTorch", "Hugging", "NPU", "반도체"],
}
NEGATIVE = ["주가", "증시", "코스피", "부고", "인사]", "[인사", "포토", "[사진", "골프", "연예", "날씨"]

PAGES_URL = ("https://sorek-charlie.github.io/AIFFEL-Quest/"
             "%EA%B3%BC%EC%A0%9C_261221_%EB%89%B4%EC%8A%A4%EB%A0%88%ED%84%B0%EC%97%90%EC%9D%B4%EC%A0%84%ED%8A%B8/site")
MAX_RETRIES = 2          # 검수 실패 시 재작성 최대 횟수
PICK_MIN, PICK_MAX = 3, 5
JUDGE_THRESHOLD = 15     # 본선 합계 점수(25점 만점) 채택 하한
PRESELECT_TOP = 24       # 예선 통과 후보 수
FULLTEXT_MIN_CHARS = 280 # RSS 요약이 이보다 짧거나 잘렸으면 원문을 가져온다

log = logging.getLogger("newsletter")


@dataclass
class Item:
    id: str
    source: str
    source_name: str
    title: str
    url: str
    rss_summary: str
    published: str
    pre_score: float = 0.0
    pre_reason: str = ""
    judge: dict = field(default_factory=dict)
    total: int = 0
    status: str = "collected"   # collected / pre_rejected / judged / rejected / selected / reserve
    reject_reason: str = ""


# ---------------------------------------------------------------- 공통 유틸
def strip_html(s: str) -> str:
    s = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", s or "", flags=re.S | re.I)
    s = re.sub(r"<br\s*/?>|</p>|</li>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    return re.sub(r"[ \t\r\f\v]+", " ", re.sub(r"\n\s*\n+", "\n", s)).strip()


def norm(s: str) -> str:
    """검수용 정규화: 공백·따옴표·일부 기호 차이를 무시한다."""
    s = html.unescape(s or "")
    s = s.replace("‘", "'").replace("’", "'").replace("“", '"').replace("”", '"').replace("·", "ㆍ")
    s = re.sub(r"[\s\"'`]+", "", s)
    return s.lower()


def parse_date(s: str) -> datetime | None:
    if not s:
        return None
    try:
        return parsedate_to_datetime(s)
    except Exception:
        pass
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception:
        return None


def http_get(url: str, **kw) -> requests.Response:
    r = requests.get(url, headers={"User-Agent": UA}, timeout=TIMEOUT, **kw)
    r.raise_for_status()
    return r


# ---------------------------------------------------------------- 1) 수집
def collect_source(src: dict, hours: int) -> list[Item]:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    out: list[Item] = []
    if src["kind"] == "hn_api":
        data = http_get(src["url"]).json()
        for h in data.get("hits", []):
            dt = datetime.fromtimestamp(int(h.get("created_at_i", 0)), timezone.utc)
            if dt < cutoff:
                continue
            url = h.get("url") or f"https://news.ycombinator.com/item?id={h['objectID']}"
            out.append(Item(id=f"hn-{h['objectID']}", source="hn", source_name=src["name"],
                            title=h.get("title", ""), url=url,
                            rss_summary=strip_html(h.get("story_text") or ""),
                            published=dt.isoformat()))
        return out

    root = ET.fromstring(http_get(src["url"]).content)
    if src["kind"] == "atom":
        ns = {"a": "http://www.w3.org/2005/Atom"}
        entries = root.findall("a:entry", ns)
        for e in entries:
            link = e.find("a:link", ns)
            url = (link.get("href") if link is not None else "").split("&utm_")[0]
            pub = (e.findtext("a:published", "", ns) or e.findtext("a:updated", "", ns))
            dt = parse_date(pub)
            if dt and dt < cutoff:
                continue
            out.append(Item(id=f"{src['id']}-{e.findtext('a:id', '', ns)[-12:]}", source=src["id"],
                            source_name=src["name"], title=strip_html(e.findtext("a:title", "", ns)),
                            url=url, rss_summary=strip_html(e.findtext("a:content", "", ns)),
                            published=dt.isoformat() if dt else ""))
    else:
        for it in root.iter("item"):
            dt = parse_date(it.findtext("pubDate", ""))
            if dt and dt < cutoff:
                continue
            url = (it.findtext("link", "") or "").strip()
            digits = re.sub(r"\D", "", url)[-14:]
            out.append(Item(id=f"{src['id']}-{digits}", source=src["id"],
                            source_name=src["name"], title=strip_html(it.findtext("title", "")),
                            url=url, rss_summary=strip_html(it.findtext("description", "")),
                            published=dt.isoformat() if dt else ""))
    return out


def collect(hours: int) -> tuple[list[Item], dict]:
    items: list[Item] = []
    stats = {}
    for src in SOURCES:
        try:
            got = collect_source(src, hours)
            stats[src["name"]] = {"count": len(got), "ok": True}
            items.extend(got)
            log.info("[수집] %-12s %3d건", src["name"], len(got))
        except Exception as e:  # 한 소스가 죽어도 나머지로 계속 진행
            stats[src["name"]] = {"count": 0, "ok": False, "error": str(e)[:200]}
            log.warning("[수집] %s 실패: %s", src["name"], e)
    # 제목 기준 중복 제거
    seen, uniq = set(), []
    for it in items:
        key = norm(it.title)[:40]
        if key in seen:
            continue
        seen.add(key)
        uniq.append(it)
    return uniq, stats


# ---------------------------------------------------------------- 2) 예선 (규칙 점수)
def keyword_score(text: str) -> tuple[int, list[str]]:
    score, hits = 0, []
    low = text.lower()
    for w, words in KEYWORDS.items():
        for k in words:
            if k.lower() in low:
                score += w
                hits.append(k)
    return score, hits


def preselect(items: list[Item]) -> list[Item]:
    now = datetime.now(timezone.utc)
    for it in items:
        ts, th = keyword_score(it.title)
        ss, sh = keyword_score(it.rss_summary[:800])
        neg = [n for n in NEGATIVE if n in it.title]
        dt = parse_date(it.published)
        age_h = (now - dt).total_seconds() / 3600 if dt else 24
        fresh = max(0.0, 6 - age_h / 6)          # 0~6점: 최근일수록 높다
        it.pre_score = round(2 * ts + ss + fresh - 10 * len(neg), 1)
        it.pre_reason = (f"제목키워드={th[:5]} 요약키워드={sh[:5]} 최신성={fresh:.1f}"
                         + (f" 감점={neg}" if neg else ""))
        if ts + ss == 0:
            it.status, it.reject_reason = "pre_rejected", "예선 탈락: AI·개발·취업 관련 키워드 없음"
        elif neg:
            it.status, it.reject_reason = "pre_rejected", f"예선 탈락: 제외 유형({', '.join(neg)})"
    alive = sorted([i for i in items if i.status == "collected"], key=lambda x: -x.pre_score)
    # 소스 다양성: 한 소스가 예선 자리를 독식하지 않도록 소스당 최대 8건
    picked, per = [], {}
    for it in alive:
        if per.get(it.source, 0) >= 8 or len(picked) >= PRESELECT_TOP:
            it.status, it.reject_reason = "pre_rejected", f"예선 탈락: 순위 밖(예선 {it.pre_score}점)"
            continue
        per[it.source] = per.get(it.source, 0) + 1
        picked.append(it)
    log.info("[예선] %d건 중 %d건 통과", len(items), len(picked))
    return picked


# ---------------------------------------------------------------- LLM
class LLM:
    """LLM 백엔드. auto: OpenAI API → Claude Code CLI(claude -p) → rules(LLM 없이 규칙 기반) 순서로 쓸 수 있는 것을 고른다.
    rules 모드에서도 파이프라인은 끝까지 돈다(선별=규칙 점수, 요약=근거 문장 발췌, 검수=코드 검수만)."""

    def __init__(self, backend: str, model: str, fast_model: str = ""):
        self.backend, self.model, self.fast_model = backend, model, fast_model or model
        self.calls = 0
        if backend == "openai":
            from openai import OpenAI
            self.client = OpenAI()
        if backend == "claude-cli":
            import shutil
            import tempfile
            self.exe = shutil.which("claude")
            self.cwd = tempfile.mkdtemp(prefix="nl_llm_")

    @classmethod
    def auto(cls, prefer: str, openai_model: str) -> "LLM":
        order = [prefer] if prefer != "auto" else ["openai", "claude-cli", "rules"]
        for b in order:
            try:
                if b == "openai" and os.getenv("OPENAI_API_KEY"):
                    llm = cls("openai", openai_model)
                    llm._raw('{"ok":true} 만 출력', fast=True)   # 한도·키 확인용 짧은 호출
                    return llm
                if b == "claude-cli":
                    llm = cls("claude-cli", os.getenv("CLAUDE_MODEL", "sonnet"), os.getenv("CLAUDE_FAST_MODEL", "haiku"))
                    if llm.exe:
                        llm._raw('{"ok":true} 만 출력', fast=True)
                        return llm
                if b == "rules":
                    return cls("rules", "rules")
            except Exception as e:
                log.warning("[LLM] %s 사용 불가: %s", b, str(e)[:160])
        return cls("rules", "rules")

    def _raw(self, prompt: str, fast: bool = False) -> str:
        self.calls += 1
        if self.backend == "openai":
            return self.client.responses.create(model=self.model, input=prompt).output_text
        if self.backend == "claude-cli":
            p = subprocess.run([self.exe, "-p", "--model", self.fast_model if fast else self.model],
                               input=prompt, capture_output=True, text=True, encoding="utf-8",
                               cwd=self.cwd, timeout=180)
            if p.returncode != 0:
                raise RuntimeError(p.stderr.strip()[:200] or p.stdout.strip()[:200])
            return p.stdout
        raise RuntimeError("rules 모드에는 LLM이 없음")

    def json(self, prompt: str, retries: int = 2, fast: bool = False) -> dict:
        last = None
        for _ in range(retries + 1):
            try:
                text = self._raw(prompt, fast).strip()
                m = re.search(r"\{.*\}", text, re.S)
                return json.loads(m.group(0) if m else text)
            except Exception as e:
                last = e
                if "spend limit" in str(e) or "insufficient_quota" in str(e):
                    break
                time.sleep(1.5)
        raise RuntimeError(f"LLM 응답 실패: {last}")

    @property
    def label(self) -> str:
        return f"{self.backend}:{self.model}" + (f" (선별 {self.fast_model})" if self.fast_model != self.model else "")


# ---------------------------------------------------------------- 3) 본선 (한 건씩 점수)
JUDGE_PROMPT = """너는 뉴스레터 편집자다. 독자: {reader}
{criteria}

아래 기사 1건만 보고 각 항목을 0~5점 정수로 매겨라. 기사끼리 비교하지 말고 기준에만 맞춰라.
[출처] {source}
[제목] {title}
[요약] {summary}

JSON만 출력:
{{"relevance": 0, "actionability": 0, "credibility": 0, "label": "AI도구|국내기업AI|채용·교육·지원|정책·규제|기타", "reason": "점수 근거 한 문장(한국어)"}}"""


def rule_judge(it: Item) -> dict:
    """LLM이 없을 때의 대체 채점: 예선 키워드 점수를 0~5 척도로 환산."""
    ts, _ = keyword_score(it.title)
    ss, _ = keyword_score(it.rss_summary[:800])
    act = any(k in it.title + it.rss_summary[:300] for k in ("공개", "출시", "오픈소스", "채용", "모집", "지원", "release", "launch", "open"))
    return {"relevance": min(5, ts // 2 + 1), "actionability": 4 if act else 2,
            "credibility": 4 if len(it.rss_summary) > 200 else 2, "label": "기타",
            "reason": "규칙 채점(LLM 미사용): 키워드·실행 단어·요약 길이 기준"}


def judge(items: list[Item], llm: LLM) -> None:
    def one(it: Item):
        if llm.backend == "rules":
            return it, rule_judge(it)
        d = llm.json(JUDGE_PROMPT.format(reader=READER, criteria=CRITERIA, source=it.source_name,
                                         title=it.title, summary=it.rss_summary[:700] or "(요약 없음)"), fast=True)
        for k in ("relevance", "actionability", "credibility"):
            d[k] = max(0, min(5, int(d.get(k, 0))))
        return it, d

    with cf.ThreadPoolExecutor(max_workers=6) as ex:
        futs = {ex.submit(one, it): it for it in items}
        for fut in cf.as_completed(futs):
            try:
                it, d = fut.result()
            except Exception as e:
                it = futs[fut]
                it.status, it.reject_reason = "rejected", f"본선 채점 실패(LLM 오류): {str(e)[:80]}"
                log.warning("[본선] 채점 실패: %s", e)
                continue
            it.judge = d
            it.total = 2 * d["relevance"] + 2 * d["actionability"] + d["credibility"]
            it.status = "judged"


def choose(items: list[Item]) -> tuple[list[Item], list[Item]]:
    """합계 점수 순, 소스당 최대 2건. 상위 PICK_MAX건은 선택, 나머지 기준 통과분은 예비(검수 실패 시 대체)."""
    ranked = sorted([i for i in items if i.status == "judged"], key=lambda x: (-x.total, -x.pre_score))
    chosen, reserve, per = [], [], {}
    for it in ranked:
        if it.total < JUDGE_THRESHOLD:
            it.status, it.reject_reason = "rejected", f"본선 탈락: {it.total}점 < 기준 {JUDGE_THRESHOLD}점 — {it.judge.get('reason', '')}"
        elif per.get(it.source, 0) >= 2:
            it.status, it.reject_reason = "reserve", f"예비: 같은 소스({it.source_name}) 2건 제한"
            reserve.append(it)
        elif len(chosen) < PICK_MAX:
            it.status = "selected"
            per[it.source] = per.get(it.source, 0) + 1
            chosen.append(it)
        else:
            it.status, it.reject_reason = "reserve", f"예비: 정원 {PICK_MAX}건 초과({it.total}점)"
            reserve.append(it)
    log.info("[본선] 선택 %d건 / 예비 %d건", len(chosen), len(reserve))
    return chosen, reserve


# ---------------------------------------------------------------- 4) 요약 + 인사이트
_robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}


def robots_allows(url: str) -> bool:
    p = urlparse(url)
    base = f"{p.scheme}://{p.netloc}"
    if base not in _robots:
        rp = urllib.robotparser.RobotFileParser()
        try:
            r = requests.get(base + "/robots.txt", headers={"User-Agent": UA}, timeout=10)
            rp.parse(r.text.splitlines() if r.status_code == 200 else [])
            _robots[base] = rp
        except Exception:
            _robots[base] = None
    rp = _robots[base]
    return True if rp is None else rp.can_fetch(UA, url)


def build_evidence(it: Item) -> dict:
    """근거 자료 만들기: RSS 요약이 충분하면 그것만, 부족하면 원문을 추가한다."""
    rss = ("[제목] " + it.title + "\n" + it.rss_summary.strip()).strip()
    truncated = rss.endswith(("…", "...")) or (it.source == "etnews")  # 전자신문 RSS는 앞부분만 준다
    need_full = len(it.rss_summary.strip()) < FULLTEXT_MIN_CHARS or truncated
    ev = {"type": "RSS 요약", "text": rss, "fulltext_note": ""}
    if not need_full:
        return ev
    if not robots_allows(it.url):
        ev["fulltext_note"] = "robots.txt가 수집을 허용하지 않아 원문 생략"
        return ev
    try:
        import trafilatura
        raw = http_get(it.url).text
        body = trafilatura.extract(raw, include_comments=False, include_tables=False) or ""
        body = body.strip()
        if len(body) > 200:
            ev["type"] = "RSS 요약 + 원문"
            ev["text"] = (rss + "\n\n[원문 발췌]\n" + body[:6000]).strip()
        else:
            ev["fulltext_note"] = "원문 본문 추출 실패(구조 미지원)"
    except Exception as e:
        ev["fulltext_note"] = f"원문 가져오기 실패: {str(e)[:80]}"
    return ev


SUM_PROMPT = """너는 '{reader}'에게 보내는 뉴스레터의 기자다.
아래 [근거]에 있는 사실만으로 한국어 요약을 써라. 근거에 없는 수치·날짜·회사명·주장은 절대 쓰지 마라.
영어 근거도 한국어로 쓴다. 과장 표현(혁명적, 압도적, 최초 등)은 근거에 있을 때만 쓴다.

[제목] {title}
[출처] {source}
[근거]
{evidence}
{feedback}
JSON만 출력:
{{
 "headline": "독자가 한눈에 이해할 제목(40자 이내)",
 "summary": "무슨 일이 있었는지 2~3문장 (근거의 사실만)",
 "insight": "이 소식이 AI 취업 준비생에게 어떤 의미인지 1~2문장 (해석은 근거 사실에 기대어)",
 "action": "독자가 이번 주에 해 볼 일 1문장",
 "evidence_quotes": ["요약의 근거가 된 [근거] 속 문장을 글자 그대로 2~3개 복사(영어면 영어 그대로)"]
}}"""


def rule_summary(it: Item, ev: dict) -> dict:
    """LLM이 없을 때: 근거에서 앞 문장 2개를 그대로 발췌하고, 인사이트는 라벨별 정해진 문장을 쓴다."""
    sents = [x.strip() for x in re.split(r"(?<=[.!?다])\s+", ev["text"].replace("\n", " ")) if len(x.strip()) > 15]
    body = " ".join(sents[:2])[:400]
    return {"headline": it.title[:60], "summary": body,
            "insight": "AI 실무에서 쓰이는 도구·사업 흐름을 보여 주는 소식으로, 포트폴리오 주제나 지원 기업 조사에 참고할 수 있다.",
            "action": "원문을 열어 관련 기술이나 회사를 한 줄로 정리해 두자.", "evidence_quotes": sents[:2]}


def summarize(it: Item, ev: dict, llm: LLM, feedback: str = "") -> dict:
    if llm.backend == "rules":
        return rule_summary(it, ev)
    fb = f"\n[이전 요약이 검수에서 떨어진 이유 — 반드시 고쳐라]\n{feedback}\n" if feedback else ""
    d = llm.json(SUM_PROMPT.format(reader=READER, title=it.title, source=it.source_name,
                                   evidence=ev["text"][:7000], feedback=fb))
    return {k: (d.get(k) if k == "evidence_quotes" else str(d.get(k, "")).strip())
            for k in ("headline", "summary", "insight", "action", "evidence_quotes")}


# ---------------------------------------------------------------- 5) 자동 검수
NUM_RE = re.compile(r"(?<![\d.,])\d[\d,\.]*\s*(?:%|퍼센트|억|조|만|천|명|개|곳|건|배|원|달러|년|월|일|시간|GB|TB|B|M|K)?")


def _num_core(tok: str) -> str:
    return re.sub(r"[,\s]", "", re.match(r"[\d,\.]+", tok).group(0)).rstrip(".")


def code_checks(s: dict, evidence: str) -> list[str]:
    issues = []
    ev_n = norm(evidence)
    ev_nums = {_num_core(t) for t in NUM_RE.findall(evidence)}   # 근거에 나온 숫자(통째로)
    for f in ("headline", "summary", "insight", "action"):
        if not s.get(f):
            issues.append(f"[형식] '{f}' 칸이 비어 있음")
    quotes = s.get("evidence_quotes") or []
    if not isinstance(quotes, list) or not quotes:
        issues.append("[근거] 근거 문장이 없음")
    else:
        for q in quotes:
            qn = norm(str(q))
            if len(qn) < 8 or qn[:60] not in ev_n:
                issues.append(f"[근거] 근거 문장이 원문에 없음: \"{str(q)[:50]}\"")
    # 숫자 대조: 요약·제목·인사이트에 나온 숫자는 근거에 그대로 있어야 한다
    for f in ("headline", "summary", "insight"):
        for tok in NUM_RE.findall(s.get(f, "")):
            core = _num_core(tok)
            if len(core) == 1 and core in "0123456789" and not tok.strip()[1:]:
                continue  # 단독 한 자리 숫자(예: '3') 는 서수·표현일 수 있어 건너뜀
            if core and core not in ev_nums:
                issues.append(f"[숫자] '{tok.strip()}'({f})가 근거에 없음")
    return issues


VERIFY_PROMPT = """너는 뉴스레터 사실 검수자다. [근거]와 [요약]을 대조하라.
major(치명) — 하나라도 있으면 발행 불가:
- 근거에 없는 사실(수치, 날짜, 회사·제품명, 발표 주체, 인과관계)이 요약/인사이트에 있다.
- 근거를 과장하거나 반대로 해석했다.
minor(경미) — 기록만 하고 발행 가능:
- 맥락 일부 누락, 표현을 조금 줄인 것, 근거에 있는 사실의 자연스러운 바꿔 쓰기.
인사이트·행동 제안은 독자를 위한 해석이므로 허용하되, 그 안에 근거와 다른 '사실'이 섞였으면 major.
문제가 없는 항목은 적지 마라.
[근거]
{evidence}

[요약]
제목: {headline}
요약: {summary}
인사이트: {insight}
행동: {action}

JSON만 출력: {{"issues": [{{"severity": "major 또는 minor", "text": "구체적 문제"}}]}}"""


def llm_check(s: dict, evidence: str, llm: LLM, notes: list | None = None) -> list[str]:
    """major 지적만 실패 사유로 돌려준다. minor 지적은 notes에 남긴다."""
    if llm.backend == "rules":
        return []
    d = llm.json(VERIFY_PROMPT.format(evidence=evidence[:7000], **{k: s.get(k, "") for k in
                                                                    ("headline", "summary", "insight", "action")}))
    major = []
    for x in d.get("issues") or []:
        if isinstance(x, str):
            x = {"severity": "major", "text": x}
        sev = str(x.get("severity", "major")).lower()
        if sev.startswith("minor"):
            if notes is not None:
                notes.append(f"[LLM-경미] {x.get('text', '')}")
        else:
            major.append(f"[LLM] {x.get('text', '')}")
    return major


def inject_fault(s: dict) -> dict:
    """시험용: 근거에 없는 수치와 문장을 끼워 넣는다."""
    bad = dict(s)
    bad["summary"] = s["summary"] + " 이 회사는 내년까지 신입 AI 개발자 1,250명을 채용할 계획이다."
    bad["headline"] = s["headline"] + " (업계 최초)"
    return bad


def process_item(it: Item, llm: LLM, fault: bool) -> dict:
    """요약 → 검수 → (실패 시 재작성) 루프. 결과와 모든 시도 기록을 돌려준다.
    - major(코드 검수 실패 포함) → 지적 사항을 주고 재작성, 최대 MAX_RETRIES회, 넘으면 건너뜀
    - minor만 있으면 → 첫 시도에 한해 1회 '다듬기' 재작성. 다듬은 결과가 major로 떨어지면 처음 요약(minor만)을 발행"""
    ev = build_evidence(it)
    attempts, feedback = [], ""
    fallback = None  # minor 지적만 있었던 요약 (다듬기 실패 시 발행용)

    def result(final, status, rewrites):
        return {"item": asdict(it), "evidence_type": ev["type"], "evidence_note": ev["fulltext_note"],
                "evidence_chars": len(ev["text"]), "final": final, "status": status,
                "rewrites": rewrites, "attempts": attempts}

    for n in range(MAX_RETRIES + 1):
        s = summarize(it, ev, llm, feedback)
        if fault and n == 0:
            s = inject_fault(s)
        notes: list[str] = []
        issues = code_checks(s, ev["text"])
        if not issues:  # 코드 검수를 통과한 것만 LLM 검수 (비용 절약)
            issues = llm_check(s, ev["text"], llm, notes)
        polish = (not issues and notes and fallback is None and n < MAX_RETRIES)
        attempts.append({"try": n + 1, "injected_fault": bool(fault and n == 0), "summary": s,
                         "passed": not issues, "issues": issues, "minor_notes": notes,
                         "action": "다듬기 재작성" if polish else ("발행" if not issues else "재작성")})
        log.info("[검수] %s 시도%d → %s %s", it.title[:30], n + 1,
                 "PASS" if not issues and not polish else ("PASS(minor→다듬기)" if polish else "FAIL"),
                 "; ".join(issues or notes)[:160])
        if not issues and not polish:
            return result(s, "passed", n)
        if polish:
            fallback = (s, n)
            feedback = "[경미한 문제 — 사실은 맞지만 더 정확히 다듬어라]\n" + "\n".join(notes)
            continue
        feedback = "\n".join(issues)
    if fallback:
        attempts.append({"try": "-", "injected_fault": False, "summary": fallback[0], "passed": True,
                         "issues": [], "minor_notes": ["다듬기 재작성이 통과하지 못해 처음의 minor-only 요약을 발행"],
                         "action": "발행(대체)"})
        return result(fallback[0], "passed", fallback[1])
    return result(None, "skipped", MAX_RETRIES)


# ---------------------------------------------------------------- 6) 발행
CSS = """
:root{--ink:#1d2433;--mute:#5b6478;--line:#e4e7ee;--bg:#f6f7fb;--acc:#3b5bdb;--ok:#2b8a3e;--bad:#c92a2a;--warn:#e67700}
*{box-sizing:border-box}body{margin:0;font-family:'Pretendard','Apple SD Gothic Neo','Malgun Gothic',system-ui,sans-serif;
background:var(--bg);color:var(--ink);line-height:1.65}
.wrap{max-width:760px;margin:0 auto;padding:28px 18px 60px}
header h1{font-size:26px;margin:0}header p{color:var(--mute);margin:6px 0 0}
nav{margin:14px 0 22px;display:flex;gap:14px;flex-wrap:wrap;font-size:14px}nav a{color:var(--acc);text-decoration:none}
.card{background:#fff;border:1px solid var(--line);border-radius:14px;padding:20px 22px;margin:16px 0}
.meta{font-size:13px;color:var(--mute);display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.badge{display:inline-block;padding:1px 8px;border-radius:99px;font-size:12px;background:#edf2ff;color:var(--acc)}
.badge.ok{background:#ebfbee;color:var(--ok)}.badge.bad{background:#fff5f5;color:var(--bad)}.badge.warn{background:#fff4e6;color:var(--warn)}
.card h2{font-size:19px;margin:8px 0}.card h2 a{color:inherit;text-decoration:none}.card h2 a:hover{text-decoration:underline}
.insight{background:#f8f9ff;border-left:3px solid var(--acc);padding:8px 12px;border-radius:6px;margin:10px 0}
.action{border-left:3px solid var(--ok);padding:4px 12px;margin:8px 0}
details{font-size:13px;color:var(--mute);margin-top:8px}details blockquote{margin:6px 0;padding-left:10px;border-left:2px solid var(--line)}
table{border-collapse:collapse;width:100%;font-size:13px;background:#fff}th,td{border:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}
th{background:#f1f3f9}.wide{max-width:1180px}footer{color:var(--mute);font-size:12px;margin-top:30px}
.empty{text-align:center;color:var(--mute);padding:40px}
"""

E = html.escape


def page(title: str, body: str, wide: bool = False, depth: int = 0) -> str:
    up = "../" * depth
    return f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{E(title)}</title>
<link rel="alternate" type="application/rss+xml" title="AI 취준생 브리핑" href="{up}feed.xml">
<style>{CSS}</style></head><body><div class="wrap{' wide' if wide else ''}">
<header><h1>📮 AI 취준생 브리핑</h1><p>AI·데이터 직무 취업 준비생을 위한 아침 뉴스레터 — 오늘 공부할 것, 지켜볼 회사, 지원할 기회</p></header>
<nav><a href="{up}index.html">최신호</a><a href="{up}archive.html">지난 호</a><a href="{up}feed.xml">RSS 구독</a></nav>
{body}
<footer>자동 생성: 수집 → 선별 → 요약 → 검수 → 발행. 요약은 원문의 근거 문장과 대조해 통과한 것만 싣습니다. 원문 저작권은 각 매체에 있습니다.</footer>
</div></body></html>"""


def render_issue(date: str, results: list[dict], run: dict, depth: int) -> str:
    passed = [r for r in results if r["status"] == "passed"]
    up = "../" * depth
    head = (f"<p class='meta'><b>{date}</b> · {len(passed)}건 · 수집 {run['collected']}건 → 예선 {run['preselected']}건 → "
            f"본선 선택 {run['selected']}건 → 검수 통과 {len(passed)}건 · "
            f"<a href='{up}runs/{date}.html'>선별·검수 기록 보기</a></p>")
    if not passed:
        return head + ("<div class='card empty'>오늘은 선별 기준과 사실 검수를 모두 통과한 소식이 없습니다.<br>"
                       "억지로 채우지 않고 내일 아침 다시 찾아오겠습니다.</div>")
    cards = []
    for i, r in enumerate(passed, 1):
        it, s = r["item"], r["final"]
        quotes = "".join(f"<blockquote>{E(str(q))}</blockquote>" for q in (s.get("evidence_quotes") or []))
        rw = f"<span class='badge warn'>재작성 {r['rewrites']}회 후 통과</span>" if r["rewrites"] else "<span class='badge ok'>검수 통과</span>"
        cards.append(f"""<article class="card"><div class="meta"><span class="badge">{i}</span>
<span class="badge">{E(it['judge'].get('label', ''))}</span><span>{E(it['source_name'])}</span>·<span>선별 {it['total']}/25점</span>{rw}</div>
<h2><a href="{E(it['url'])}" target="_blank" rel="noopener">{E(s['headline'])}</a></h2>
<p>{E(s['summary'])}</p>
<div class="insight">💡 <b>취준생에게 의미</b> — {E(s['insight'])}</div>
<div class="action">✅ <b>이번 주 해 볼 일</b> — {E(s['action'])}</div>
<details><summary>근거 ({E(r['evidence_type'])}) · 원제목: {E(it['title'])}</summary>{quotes}</details></article>""")
    return head + "\n".join(cards)


def render_run(date: str, items: list[Item], results: list[dict], run: dict) -> str:
    rows = []
    order = {"selected": 0, "reserve": 1, "rejected": 2, "pre_rejected": 3, "collected": 4}
    for it in sorted(items, key=lambda x: (order.get(x.status, 9), -x.total, -x.pre_score)):
        j = it.judge
        sc = f"{j.get('relevance','-')}/{j.get('actionability','-')}/{j.get('credibility','-')} = <b>{it.total}</b>" if j else "-"
        st = {"selected": "<span class='badge ok'>선택</span>", "reserve": "<span class='badge warn'>예비</span>",
              "rejected": "<span class='badge bad'>본선 탈락</span>",
              "pre_rejected": "<span class='badge bad'>예선 탈락</span>"}.get(it.status, it.status)
        reason = j.get("reason", "") if it.status == "selected" else it.reject_reason
        rows.append(f"<tr><td>{st}</td><td>{E(it.source_name)}</td><td><a href='{E(it.url)}' target='_blank'>{E(it.title[:80])}</a></td>"
                    f"<td>{it.pre_score}<br><small>{E(it.pre_reason)}</small></td><td>{sc}</td><td>{E(reason)}</td></tr>")
    vrows = []
    for r in results:
        for a in r["attempts"]:
            vrows.append(f"<tr><td>{E(r['item']['title'][:50])}</td><td>{a['try']}{' (고장 주입)' if a['injected_fault'] else ''}</td>"
                         f"<td>{'<span class=badge ok>PASS</span>' if a['passed'] else '<span class=badge bad>FAIL</span>'}<br><small>{E(a.get('action', ''))}</small></td>"
                         f"<td>{E(a['summary'].get('headline',''))}<br><small>{E(a['summary'].get('summary',''))}</small></td>"
                         f"<td>{'<br>'.join(E(x) for x in a['issues'] + a.get('minor_notes', [])) or '-'}</td></tr>")
        vrows.append(f"<tr><td colspan=5><b>최종 처리: {'발행' if r['status']=='passed' else '건너뜀(재작성 한도 초과) → 예비 후보로 대체'}</b>"
                     f" · 근거 {E(r['evidence_type'])} {r['evidence_chars']}자 {E(r['evidence_note'])}</td></tr>")
    src = "".join(f"<li>{E(k)}: {v['count']}건{' ✅' if v['ok'] else ' ❌ ' + E(v.get('error',''))}</li>" for k, v in run["sources"].items())
    return f"""<h2>{date} 실행 기록</h2>
<div class="card"><b>독자</b>: {E(READER)}<br><b>선별 기준</b><pre style="white-space:pre-wrap;font-size:13px">{E(CRITERIA)}</pre>
<b>방법</b>: 예선(키워드·최신성 규칙 점수, 상위 {PRESELECT_TOP}건) → 본선(LLM이 한 건씩 관련성×2 + 실행가능성×2 + 신뢰도, 25점 만점, {JUDGE_THRESHOLD}점 이상, 소스당 2건, 최대 {PICK_MAX}건)
<br><b>수집</b><ul>{src}</ul><b>모델</b>: {E(run['model'])} · LLM 호출 {run['llm_calls']}회 · 소요 {run['elapsed_sec']}초</div>
<h3>검수 기록 (요약 시도별)</h3><table><tr><th>기사</th><th>시도</th><th>결과</th><th>요약</th><th>검수 지적</th></tr>{''.join(vrows)}</table>
<h3>선별 기록 (전체 {len(items)}건 · 점수: 관련성/실행가능성/신뢰도 = 합계)</h3>
<table><tr><th>상태</th><th>소스</th><th>제목</th><th>예선 점수</th><th>본선 점수</th><th>사유</th></tr>{''.join(rows)}</table>"""


def write_site(site: Path, date: str, items, results, run) -> None:
    (site / "issues").mkdir(parents=True, exist_ok=True)
    (site / "runs").mkdir(parents=True, exist_ok=True)
    (site / "issues" / f"{date}.html").write_text(page(f"AI 취준생 브리핑 {date}", render_issue(date, results, run, 1), depth=1), "utf-8")
    (site / "index.html").write_text(page(f"AI 취준생 브리핑 — 최신호 {date}", render_issue(date, results, run, 0)), "utf-8")
    (site / "runs" / f"{date}.html").write_text(page(f"실행 기록 {date}", render_run(date, items, results, run), wide=True, depth=1), "utf-8")
    # 지난 호 목록 + RSS 피드
    issues = sorted((p.stem for p in (site / "issues").glob("*.html")), reverse=True)
    lis = "".join(f"<li><a href='issues/{d}.html'>{d}</a> · <a href='runs/{d}.html'>실행 기록</a></li>" for d in issues)
    (site / "archive.html").write_text(page("지난 호", f"<div class='card'><h2>지난 호</h2><ul>{lis}</ul></div>"), "utf-8")
    base = os.getenv("NEWSLETTER_BASE_URL", "").strip().rstrip("/") or PAGES_URL
    entries = []
    for d in issues[:30]:
        dt = datetime.strptime(d, "%Y-%m-%d").replace(hour=7, tzinfo=KST)
        entries.append(f"<item><title>AI 취준생 브리핑 {d}</title><link>{base}/issues/{d}.html</link>"
                       f"<guid>{base}/issues/{d}.html</guid><pubDate>{format_datetime(dt)}</pubDate></item>")
    (site / "feed.xml").write_text(f"""<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>
<title>AI 취준생 브리핑</title><link>{base}/</link><description>AI 취업 준비생을 위한 아침 뉴스레터</description>
{''.join(entries)}</channel></rss>""", "utf-8")
    (site / ".nojekyll").write_text("", "utf-8")


def send_webhooks(date: str, results: list[dict]) -> list[str]:
    """DISCORD_WEBHOOK_URL / SLACK_WEBHOOK_URL 이 있으면 같은 내용을 보낸다 (주소는 .env에만 둔다)."""
    passed = [r for r in results if r["status"] == "passed"]
    lines = [f"📮 AI 취준생 브리핑 {date} ({len(passed)}건)"]
    for i, r in enumerate(passed, 1):
        s = r["final"]
        lines.append(f"\n{i}. {s['headline']}\n{s['summary']}\n💡 {s['insight']}\n✅ {s['action']}\n🔗 {r['item']['url']}")
    if not passed:
        lines.append("오늘은 기준과 검수를 통과한 소식이 없습니다.")
    text, sent = "\n".join(lines), []
    for env, payload in (("DISCORD_WEBHOOK_URL", lambda t: {"content": t[:1990]}),
                         ("SLACK_WEBHOOK_URL", lambda t: {"text": t})):
        url = os.getenv(env, "").strip()
        if not url:
            continue
        try:
            requests.post(url, json=payload(text), timeout=TIMEOUT).raise_for_status()
            sent.append(env.split("_")[0].title())
        except Exception as e:
            log.warning("[발행] %s 실패: %s", env, e)
    return sent


def git_push(repo_dir: Path, date: str) -> str:
    def g(*a):
        return subprocess.run(["git", *a], cwd=repo_dir, capture_output=True, text=True, encoding="utf-8")
    g("add", "-A", ".")
    c = g("commit", "-m", f"뉴스레터 에이전트: {date} 호 발행")
    if "nothing to commit" in (c.stdout + c.stderr):
        return "변경 없음"
    p = g("push")
    return "push 완료" if p.returncode == 0 else f"push 실패: {p.stderr.strip()[:200]}"


# ---------------------------------------------------------------- main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="AI 취준생 브리핑 뉴스레터 에이전트")
    ap.add_argument("--hours", type=int, default=36, help="최근 N시간 소식만 수집")
    ap.add_argument("--model", default=os.getenv("OPENAI_MODEL", "gpt-5.4-mini"), help="openai 백엔드 모델")
    ap.add_argument("--llm", default=os.getenv("NEWSLETTER_LLM", "auto"), choices=["auto", "openai", "claude-cli", "rules"])
    ap.add_argument("--site", default=str(ROOT / "site"), help="발행할 웹 폴더(GitHub Pages)")
    ap.add_argument("--push", action="store_true", help="발행 후 git commit/push")
    ap.add_argument("--inject-fault", action="store_true", help="첫 기사 첫 요약에 틀린 내용을 넣어 검수 시험")
    ap.add_argument("--date", default=datetime.now(KST).strftime("%Y-%m-%d"))
    args = ap.parse_args(argv)

    try:
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env")
    except ImportError:
        pass
    for stream in (sys.stdout, sys.stderr):   # Windows 콘솔(cp949)에서도 로그가 깨지지 않게
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    run_dir = ROOT / "runs" / args.date
    run_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout),
                                  logging.FileHandler(run_dir / "run.log", "w", "utf-8")])
    t0 = time.time()
    llm = LLM.auto(args.llm, args.model)
    log.info("[LLM] 사용 백엔드: %s", llm.label)

    items, stats = collect(args.hours)                       # 1
    finalists = preselect(items)                             # 2
    judge(finalists, llm)                                    # 3
    chosen, reserve = choose(finalists)

    results: list[dict] = []                                 # 4 + 5

    def safe_process(it: Item, fault: bool) -> dict:
        try:
            return process_item(it, llm, fault)
        except Exception as e:  # 요약 단계 오류도 발행을 멈추지 않는다
            log.warning("[요약] %s 오류로 건너뜀: %s", it.title[:30], e)
            return {"item": asdict(it), "evidence_type": "-", "evidence_note": f"오류: {str(e)[:120]}",
                    "evidence_chars": 0, "final": None, "status": "skipped", "rewrites": 0, "attempts": []}

    batch = list(chosen)
    first = True
    while batch:
        with cf.ThreadPoolExecutor(max_workers=5) as ex:   # 기사별 요약·검수를 병렬로
            futs = [ex.submit(safe_process, it, args.inject_fault and first and i == 0) for i, it in enumerate(batch)]
            done = [f.result() for f in futs]
        first = False
        for it, r in zip(batch, done):
            results.append(r)
            if r["status"] == "skipped":
                it.status, it.reject_reason = "rejected", "검수 실패: 재작성 한도 초과로 건너뜀"
        passed_n = sum(x["status"] == "passed" for x in results)
        need = PICK_MIN - passed_n
        batch = []
        while need > 0 and reserve:          # 3건을 못 채우면 예비 후보를 투입
            nxt = reserve.pop(0)
            nxt.status, nxt.reject_reason = "selected", "예비 → 대체 투입(검수 탈락분 보충)"
            log.info("[대체] 예비 후보 투입: %s", nxt.title[:40])
            batch.append(nxt)
            need -= 1
    for r in results:   # 기록용 상태 동기화
        r["item"]["status"] = next((i.status for i in finalists if i.id == r["item"]["id"]), r["item"]["status"])

    run = {"date": args.date, "model": llm.label, "sources": stats, "collected": len(items),
           "preselected": len(finalists), "selected": len(chosen),
           "passed": sum(r["status"] == "passed" for r in results),
           "skipped": sum(r["status"] == "skipped" for r in results),
           "llm_calls": llm.calls, "elapsed_sec": round(time.time() - t0, 1),
           "inject_fault": args.inject_fault}
    (run_dir / "selection_log.json").write_text(json.dumps([asdict(i) for i in items], ensure_ascii=False, indent=1), "utf-8")
    (run_dir / "verify_log.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), "utf-8")

    site = Path(args.site)                                   # 6
    write_site(site, args.date, items, results, run)
    run["webhooks"] = send_webhooks(args.date, results)
    if args.push:
        run["git"] = git_push(ROOT, args.date)
    (run_dir / "run_summary.json").write_text(json.dumps(run, ensure_ascii=False, indent=1), "utf-8")
    log.info("[완료] %s", json.dumps(run, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
