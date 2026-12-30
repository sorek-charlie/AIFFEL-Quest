"""과제제출 HTML 쪽을 GitHub에서 그대로 보이는 마크다운으로 바꾼다 (표준 라이브러리만 쓴다).

make_report.py 가 만든 HTML만 다루면 되므로, 그 HTML이 쓰는 태그만 처리한다:
section/h2~h4/p/ul/ol/li/table/div.quote/div.kpis/figure/img/pre.mermaid/a/b/code/span.tag
그림 막대(div.charts, div.legend, p.hint)는 바로 뒤에 같은 값의 표가 있으므로 건너뛴다.
"""
import html
import re
from html.parser import HTMLParser
from urllib.parse import quote

VOID = {"img", "br", "meta", "hr", "input", "link"}
BLOCK = {"section", "div", "h1", "h2", "h3", "h4", "h5", "h6", "p", "ul", "ol", "table", "pre", "figure", "blockquote", "header", "main", "nav", "footer"}
SKIP_CLASSES = {"charts", "legend", "hint"}


class Node:
    def __init__(self, tag, attrs=None, parent=None):
        self.tag, self.attrs, self.parent, self.children = tag, dict(attrs or []), parent, []

    @property
    def cls(self):
        return set((self.attrs.get("class") or "").split())


class _Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("root")
        self.cur = self.root

    def handle_starttag(self, tag, attrs):
        n = Node(tag, attrs, self.cur)
        self.cur.children.append(n)
        if tag not in VOID:
            self.cur = n

    def handle_startendtag(self, tag, attrs):
        self.cur.children.append(Node(tag, attrs, self.cur))

    def handle_endtag(self, tag):
        n = self.cur
        while n is not None and n.tag != tag:
            n = n.parent
        if n is not None and n.parent is not None:
            self.cur = n.parent

    def handle_data(self, data):
        self.cur.children.append(data)


def text_of(n):
    if isinstance(n, str):
        return n
    return "".join(text_of(c) for c in n.children)


class Converter:
    def __init__(self, link_map=None, img_prefix=""):
        self.link_map = link_map or {}      # "과제결과05_....html" → "#과제결과05--..."
        self.img_prefix = img_prefix        # 그림 경로 앞에 붙일 폴더

    # ── 줄 안 ──────────────────────────────────────────────
    def inline(self, n):
        if isinstance(n, str):
            return re.sub(r"\s+", " ", n)
        if n.cls & SKIP_CLASSES:
            return ""
        t = n.tag
        inner = "".join(self.inline(c) for c in n.children)
        if t == "br":
            return "\n"
        if t in ("b", "strong"):
            s = inner.strip()
            return f"**{s}**" if s else ""
        if t in ("i", "em"):
            s = inner.strip()
            return f"*{s}*" if s else ""
        if t == "code":
            return f"`{text_of(n).strip()}`"
        if t == "a":
            href = n.attrs.get("href", "")
            href = self.link_map.get(href, href)
            s = inner.strip()
            return f"[{s}]({href})" if href and s else s
        if t == "img":
            src = n.attrs.get("src", "")
            return f"![{n.attrs.get('alt', '')}]({quote(self.img_prefix + src)})"
        if t == "span" and re.search(r"font-weight:\s*(700|bold)", n.attrs.get("style", "")):
            s = inner.strip()
            return f"**{s}**" if s else ""
        if t == "span" and "tag" in n.cls:
            mark = {"ok": "✅", "warn": "⚠️", "bad": "❌"}
            m = next((mark[c] for c in n.cls if c in mark), "")
            return f"{m} {inner.strip()}".strip()
        return inner

    # ── 덩어리 ─────────────────────────────────────────────
    def blocks(self, n, hshift=1):
        """노드의 자식들을 마크다운 덩어리 목록으로."""
        out, buf = [], []

        def flush():
            s = "".join(buf).strip()
            if s:
                out.append(self._clean_para(s))
            buf.clear()

        tl = []

        def flush_tl():
            if tl:
                out.append(self.timeline(tl))
                tl.clear()

        for c in n.children:
            if not isinstance(c, str) and c.tag == "div" and "tl" in c.cls:
                flush()
                tl.append(c)
                continue
            if isinstance(c, str) and not c.strip() and tl:
                continue
            flush_tl()
            if isinstance(c, str) or (c.tag not in BLOCK and c.tag != "li"):
                buf.append(self.inline(c))
            else:
                flush()
                out += self.block(c, hshift)
        flush_tl()
        flush()
        return [b for b in out if b.strip()]

    def timeline(self, rows, width=36):
        """데모의 시간 막대(div.tl)를 표로: 막대는 글자로 그린다 (░ 기다림, █ 일한 시간)."""
        items = []
        for r in rows:
            m = re.search(r"([\d.]+)→([\d.]+)초", r.attrs.get("title", ""))
            a, b = (float(m.group(1)), float(m.group(2))) if m else (0.0, 0.0)
            name = self.inline(next((c for c in r.children if not isinstance(c, str) and c.tag == "span"), "")).strip()
            kind = "기획·점검·종합" if "c" in r.cls else ("다시 맡긴 시도" if "r" in r.cls else "워커 첫 시도")
            items.append((name, kind, a, b))
        total = max([b for *_, b in items] or [1]) or 1
        lines = ["| 구간 | 종류 | 시작(초) | 끝(초) | 걸린 시간 | 막대 (░ 기다림 · █ 일함) |", "|---|---|---|---|---|---|"]
        for name, kind, a, b in items:
            lead = round(a / total * width)
            dur = max(1, round((b - a) / total * width))
            bar = "░" * lead + "█" * min(dur, width - lead if width > lead else 1)
            lines.append(f"| {name} | {kind} | {a:.1f} | {b:.1f} | {b - a:.1f}초 | `{bar}` |")
        return "\n".join(lines)

    def block(self, n, hshift=1):
        t, cls = n.tag, n.cls
        if cls & SKIP_CLASSES or t in ("nav", "footer", "script", "style"):
            return []
        if t in ("h1", "h2", "h3", "h4", "h5", "h6"):
            lvl = min(6, int(t[1]) + hshift)
            return ["#" * lvl + " " + self.inline(n).strip()]
        if t == "p":
            s = self.inline(n).strip()
            return [self._clean_para(s)] if s else []
        if t in ("ul", "ol"):
            items = []
            for k, li in enumerate([c for c in n.children if not isinstance(c, str) and c.tag == "li"], 1):
                s = " ".join(self._clean_para(b).replace("\n", "<br>") for b in self.blocks(li, hshift)) or ""
                items.append(f"{k}. {s}" if t == "ol" else f"- {s}")
            return ["\n".join(items)] if items else []
        if t == "table":
            return [self.table(n)]
        if t == "pre":
            if "mermaid" in cls:
                return ["```mermaid\n" + html.unescape(text_of(n)).strip() + "\n```"]
            return ["```\n" + text_of(n).rstrip() + "\n```"]
        if t == "figure":
            img = next((c for c in n.children if not isinstance(c, str) and c.tag == "img"), None)
            cap = next((c for c in n.children if not isinstance(c, str) and c.tag == "figcaption"), None)
            parts = []
            if img is not None:
                parts.append(self.inline(img))
            if cap is not None:
                parts.append(f"*{self.inline(cap).strip()}*")
            return ["\n\n".join(parts)] if parts else []
        if t == "div" and "kpis" in cls:
            kp = [c for c in n.children if not isinstance(c, str) and "kpi" in c.cls]
            vals, labs = [], []
            for k in kp:
                b = next((c for c in k.children if not isinstance(c, str) and c.tag == "b"), None)
                s = next((c for c in k.children if not isinstance(c, str) and c.tag == "span"), None)
                vals.append(f"**{re.sub(r'\\s+', ' ', text_of(b)).strip()}**" if b is not None else "")
                labs.append(self.inline(s).strip() if s is not None else "")
            if not kp:
                return []
            return ["| " + " | ".join(labs) + " |\n|" + "---|" * len(labs) + "\n| " + " | ".join(vals) + " |"]
        if t == "div" and "quote" in cls and all(isinstance(c, str) for c in n.children):
            lines = [l.strip() for l in text_of(n).split("\n") if l.strip()]
            return ["\n".join("> " + l + ("  " if k < len(lines) - 1 else "") for k, l in enumerate(lines))] if lines else []
        if t == "div" and "quote" in cls:
            inner = self.blocks(n, hshift)
            text = "\n\n".join(inner)
            return ["\n".join(("> " + l) if l.strip() else ">" for l in text.split("\n"))]
        # section, div, header 등: 자식을 그대로 펼친다
        return self.blocks(n, hshift)

    def table(self, n):
        rows = []
        for tr in self._find(n, "tr"):
            cells = [c for c in tr.children if not isinstance(c, str) and c.tag in ("th", "td")]
            rows.append([self.cell(c) for c in cells])
        if not rows:
            return ""
        width = max(len(r) for r in rows)
        rows = [r + [""] * (width - len(r)) for r in rows]
        head, body = rows[0], rows[1:]
        lines = ["| " + " | ".join(head) + " |", "|" + "---|" * width]
        lines += ["| " + " | ".join(r) + " |" for r in body]
        return "\n".join(lines)

    def cell(self, c):
        parts = self.blocks(c) if any(not isinstance(x, str) and x.tag in BLOCK for x in c.children) else [self.inline(c)]
        s = "<br>".join(p.strip() for p in parts if p.strip())
        s = s.replace("\n", "<br>").replace("|", "\\|")
        return re.sub(r"\s+", " ", s).strip()

    def _find(self, n, tag):
        for c in n.children:
            if isinstance(c, str):
                continue
            if c.tag == tag:
                yield c
            else:
                yield from self._find(c, tag)

    @staticmethod
    def _clean_para(s):
        lines = [re.sub(r"[ \t]+", " ", l).strip() for l in s.split("\n")]
        return "\n".join(l for l in lines if l)


def convert(body_html, link_map=None, img_prefix="", hshift=1):
    p = _Tree()
    p.feed(body_html)
    return "\n\n".join(Converter(link_map, img_prefix).blocks(p.root, hshift)).strip() + "\n"


def gh_slug(text):
    """GitHub 제목 앵커 규칙: 소문자, 글자·숫자·공백·-·_ 만 남기고, 공백은 - 로."""
    s = text.strip().lower()
    s = re.sub(r"[^\w\- ]", "", s)
    return s.replace(" ", "-")
