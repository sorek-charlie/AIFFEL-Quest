"""LangGraph 콤비 탐색 에이전트.

understand(질문 읽기) → retrieve(그래프 조회) → generate(답 만들기)
                                     └ 결과가 비면 → no_evidence(근거 없음, LLM을 부르지 않음)
"""
import os, re, sys
from collections import defaultdict
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from build_graph import build

MAX_TRIPLES = 30          # 답 만들기 노드에 넘길 삼중항 상한. 전후 에이전트에 똑같이 적용한다.


class State(TypedDict, total=False):
    question: str
    intent: str           # top_partner | top_global | pair | award | genre | unknown
    entities: list        # 질문에서 찾은 그래프 노드
    want: str             # top_partner에서 찾는 쪽: 배우 | 감독
    year: str
    triples: list         # 조회한 삼중항 [주어, 관계, 목적어, 속성]
    path: str             # 따라간 관계
    truncated: bool       # 상한 때문에 잘렸는가
    answer: str


def make_agent(g, limit=MAX_TRIPLES):
    names = sorted((n for n, d in g.nodes(data=True) if d["type"] in ("Person", "Film", "Award") and len(n) >= 2), key=len, reverse=True)

    def understand(s):
        q, rest, found = s["question"], s["question"], []
        for n in names:                                # 긴 이름부터 맞춰 '괴물'이 '괴물 2'를 가로채지 않게 한다
            m = re.search(r"(?<![가-힣A-Za-z0-9])" + re.escape(n), rest)
            if m:
                found.append((q.find(n), n))
                rest = rest.replace(n, " " * len(n))
        ents = [n for _, n in sorted(found)]
        people = [e for e in ents if g.nodes[e]["type"] == "Person"]
        year = re.search(r"(\d{4})년", q)
        if "가장 많이" in q and re.search(r"전체|콤비|조합", q):
            intent = "top_global"
        elif "가장 많이" in q:
            intent = "top_partner"
        elif re.search(r"받은 상|수상", q):
            intent = "award"
        elif "장르" in q:
            intent = "genre"
        elif len(people) >= 2:
            intent = "pair"
        else:
            intent = "unknown"
        want = "감독" if re.search(r"가장 많이.*감독", q) else "배우"
        return {"intent": intent, "entities": ents, "want": want, "year": year.group(1) if year else ""}

    def triple(h, r, t):
        d = g.edges[h, t, r]
        p = {"count": d["count"], "films": d["films"]} if r == "WORKED_WITH" else (d["props"] or {})
        return [h, r, t, p]

    has_ww = any(r == "WORKED_WITH" for *_, r in g.edges(keys=True))

    def evidence(d, a, films):
        return [x for f in films for x in (triple(d, "DIRECTED", f), triple(a, "ACTED_IN", f))]

    def retrieve(s):
        out, path = [], "질문에 나온 인물을 그래프에서 찾지 못함"
        awards = [e for e in s["entities"] if g.nodes[e]["type"] == "Award"]
        ents = [e for e in s["entities"] if g.nodes[e]["type"] != "Award"]
        person = next((e for e in ents if g.nodes[e]["type"] == "Person"), None)
        if s["intent"] in ("top_partner", "top_global") and has_ww and (person or s["intent"] == "top_global"):
            edges = [(d["count"], h, t, d["films"]) for h, t, r, d in g.edges(keys=True, data=True) if r == "WORKED_WITH"]
            if s["intent"] == "top_partner":
                side = 1 if s["want"] == "배우" else 2     # 배우를 찾으면 시작 인물은 감독 쪽
                edges = [e for e in edges if e[side] == person]
            edges.sort(key=lambda e: (-e[0], e[1], e[2]))
            path = "(감독)-[WORKED_WITH]->(배우) 를 count 순으로"
            out = [triple(h, "WORKED_WITH", t) for _, h, t, _ in edges[:5]]
            if edges:
                out += evidence(edges[0][1], edges[0][2], edges[0][3])
        elif s["intent"] == "top_partner" and person:
            first, second = ("DIRECTED", "ACTED_IN") if s["want"] == "배우" else ("ACTED_IN", "DIRECTED")
            path = f"({person})-[{first}]->(영화)<-[{second}]-({s['want']})"
            for f in sorted(t for _, t, r in g.out_edges(person, keys=True) if r == first):
                others = sorted(h for h, _, r in g.in_edges(f, keys=True) if r == second and h != person)
                if others:
                    out += [triple(person, first, f)] + [triple(o, second, f) for o in others]
        elif s["intent"] == "top_global":
            path = "시작 노드가 없고 횟수를 담은 관계도 없음"
        elif s["intent"] == "pair":
            a, b = [e for e in ents if g.nodes[e]["type"] == "Person"][:2]
            path = "(감독)-[DIRECTED]->(영화)<-[ACTED_IN]-(배우)"
            for d, c in ((a, b), (b, a)):
                films = {t for _, t, r in g.out_edges(d, keys=True) if r == "DIRECTED"} & {t for _, t, r in g.out_edges(c, keys=True) if r == "ACTED_IN"}
                out += evidence(d, c, sorted(films))
        elif s["intent"] in ("award", "genre") and ents:
            rel = "WON_AWARD" if s["intent"] == "award" else "HAS_GENRE"
            path = f"({ents[0]})-[{rel}]->"
            for _, t, r in g.out_edges(ents[0], keys=True):
                if r == rel and not (rel == "WON_AWARD" and awards and t not in awards):
                    x = triple(ents[0], rel, t)
                    if rel == "WON_AWARD" and s["year"]:
                        x[3] = [p for p in x[3] if p.get("year") == s["year"]]
                        if not x[3]:
                            continue
                    out.append(x)
        return {"triples": out[:limit], "path": path, "truncated": len(out) > limit}

    def template_answer(s):
        """조회한 삼중항만 보고 답한다."""
        T, intent = s["triples"], s["intent"]
        if intent in ("top_partner", "top_global"):
            ww = [t for t in T if t[1] == "WORKED_WITH"]
            if ww:
                best = [t for t in ww if t[3]["count"] == ww[0][3]["count"]]
                if intent == "top_global":
                    who = " / ".join(f"{t[0]} 감독과 {t[2]}" for t in best)
                else:
                    who = ", ".join(t[2] if s["want"] == "배우" else t[0] for t in best)
                return f"{who} ({best[0][3]['count']}편): {', '.join(best[0][3]['films'])}"
            rel, films = ("ACTED_IN" if s["want"] == "배우" else "DIRECTED"), defaultdict(list)
            for h, r, t, _ in T:
                if r == rel and h not in s["entities"]:
                    films[h].append(t)
            top = max(map(len, films.values()))
            best = sorted(h for h in films if len(films[h]) == top)
            more = f" 외 {len(best) - 5}명" if len(best) > 5 else ""
            return f"{', '.join(best[:5])}{more} (조회 범위에서 {top}편)" + (f": {', '.join(films[best[0]])}" if len(best) == 1 else "")
        if intent == "pair":
            f = sorted({t[2] for t in T})
            return f"{len(f)}편: {', '.join(f)}"
        if intent == "award":
            return " / ".join(dict.fromkeys(f"{t[2]} {p.get('category', '')}".strip() for t in T for p in (t[3] or [{}])))
        return ", ".join(t[2] for t in T)

    def generate(s):
        ans = template_answer(s)
        if os.getenv("OPENAI_API_KEY") and os.getenv("USE_LLM") == "1":    # 선택: 문장만 다듬는다
            from openai import OpenAI
            msg = f"질문: {s['question']}\n조회한 삼중항: {s['triples']}\n계산 결과: {ans}\n계산 결과와 삼중항에 있는 내용만으로 한국어 두 문장 이내로 답하라."
            r = OpenAI().chat.completions.create(model=os.environ["OPENAI_MODEL"], messages=[{"role": "user", "content": msg}])
            ans = r.choices[0].message.content
        return {"answer": ans + (" ※ 조회 결과가 상한에서 잘렸습니다." if s["truncated"] else "")}

    def no_evidence(s):
        return {"answer": "그래프에서 근거를 찾지 못했습니다."}

    b = StateGraph(State)
    for n, f in (("understand", understand), ("retrieve", retrieve), ("generate", generate), ("no_evidence", no_evidence)):
        b.add_node(n, f)
    b.add_edge(START, "understand")
    b.add_edge("understand", "retrieve")
    b.add_conditional_edges("retrieve", lambda s: "generate" if s["triples"] else "no_evidence", ["generate", "no_evidence"])
    b.add_edge("generate", END)
    b.add_edge("no_evidence", END)
    return b.compile()


if __name__ == "__main__":
    q = " ".join(sys.argv[1:]) or "김지운 감독과 가장 많이 함께한 배우는?"
    before, after, _ = build()
    for name, g in (("바꾸기 전", before), ("바꾼 뒤", after)):
        r = make_agent(g).invoke({"question": q})
        print(f"[{name}] {r['answer']}\n  따라간 길: {r['path']} | 조회한 삼중항 {len(r['triples'])}개")
