"""스키마 변경을 적용해 '바꾸기 전'과 '바꾼 뒤' 그래프를 만든다.

바꾸기 전: 원래 관계 8종. 바꾼 뒤: 콤비 탐색에 쓰는 관계 3종 + 계산한 WORKED_WITH.
두 그래프는 같은 정리(중복 영화 합치기, 같은 엣지 합치기)를 거친 같은 삼중항에서 출발한다.
그래야 둘의 차이가 데이터 정리가 아니라 스키마에서 왔다고 말할 수 있다.
"""
import csv, json, re, urllib.request
from collections import Counter, defaultdict
from pathlib import Path

import networkx as nx

ROOT = Path(__file__).parent
TRIPLES = ROOT / "data" / "triples_gpt-5.6-luna.json"
PREBUILT_URL = "https://raw.githubusercontent.com/88chacha/cinephile-agent-data/main/data/prebuilt/triples_gpt-5.6-luna.json"
KEEP = {"DIRECTED", "ACTED_IN", "HAS_GENRE"}          # 바꾼 뒤 그래프에 남기는 관계


def load_triples():
    if not TRIPLES.exists():
        TRIPLES.parent.mkdir(exist_ok=True)
        urllib.request.urlretrieve(PREBUILT_URL, TRIPLES)
    return json.loads(TRIPLES.read_text(encoding="utf-8"))


def film_key(name):
    """'괴물 (2006년 영화)' → '괴물', '초록 물고기' → '초록물고기'"""
    name = re.sub(r"\s*\((?:\d{4}년\s*)?영화\)$", "", name)
    return re.sub(r"[\W_]", "", name).lower()


def merge_films(triples):
    """이름만 다른 같은 영화를 하나로 합친다. 감독이 서로 다르면 다른 영화로 보고 두지 않는다."""
    films, directors = Counter(), defaultdict(set)
    for t in triples:
        for n, ty in ((t["h"], t["h_type"]), (t["t"], t["t_type"])):
            if ty == "Film":
                films[n] += 1
        if t["r"] == "DIRECTED":
            directors[t["t"]].add(t["h"])
    groups = defaultdict(list)
    for f in films:
        groups[film_key(f)].append(f)
    alias = {}
    for names in groups.values():
        names.sort(key=lambda n: ("(" in n, -films[n], n))
        for other in names[1:]:
            a, b = directors[names[0]], directors[other]
            if not a or not b or a & b:
                alias[other] = names[0]
    out = []
    for t in triples:
        t = dict(t)
        if t["h_type"] == "Film":
            t["h"] = alias.get(t["h"], t["h"])
        if t["t_type"] == "Film":
            t["t"] = alias.get(t["t"], t["t"])
        out.append(t)
    return out, alias


def to_graph(triples):
    """(주어, 관계, 목적어)가 같으면 엣지 하나로 합치고, 출처와 속성은 모아 둔다."""
    g = nx.MultiDiGraph()
    for t in triples:
        g.add_node(t["h"], type=t["h_type"])
        g.add_node(t["t"], type=t["t_type"])
        if not g.has_edge(t["h"], t["t"], key=t["r"]):
            g.add_edge(t["h"], t["t"], key=t["r"], sources=[], props=[])
        e = g.edges[t["h"], t["t"], t["r"]]
        if t["source"] not in e["sources"]:
            e["sources"].append(t["source"])
        if t["props"] and t["props"] not in e["props"]:
            e["props"].append(t["props"])
    return g


def add_worked_with(g):
    """같은 영화를 (감독)-[DIRECTED]-> 와 (배우)-[ACTED_IN]-> 이 가리키면 함께한 영화로 센다."""
    pairs = defaultdict(set)
    for film, d in g.nodes(data=True):
        if d["type"] != "Film":
            continue
        ins = list(g.in_edges(film, keys=True))
        for director in [h for h, _, r in ins if r == "DIRECTED"]:
            for actor in [h for h, _, r in ins if r == "ACTED_IN"]:
                if director != actor:                  # 감독이 직접 출연한 경우는 콤비가 아니다
                    pairs[director, actor].add(film)
    for (d, a), films in pairs.items():
        g.add_edge(d, a, key="WORKED_WITH", count=len(films), films=sorted(films), sources=["computed"], props=[])
    return g


def build():
    triples, alias = merge_films(load_triples())
    before = to_graph(triples)
    after = add_worked_with(to_graph([t for t in triples if t["r"] in KEEP]))
    return before, after, alias


def relation_counts(g):
    return Counter(r for _, _, r in g.edges(keys=True))


if __name__ == "__main__":
    before, after, alias = build()
    print("원래 삼중항", len(load_triples()), "| 합친 영화 이름", alias)
    b, a = relation_counts(before), relation_counts(after)
    rows = [("노드", before.number_of_nodes(), after.number_of_nodes()),
            ("엣지", before.number_of_edges(), after.number_of_edges())]
    rows += [(r, b[r], a[r]) for r in sorted(b | a, key=lambda r: -(b[r] + a[r]))]
    (ROOT / "output").mkdir(exist_ok=True)
    with open(ROOT / "output" / "counts.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["항목", "바꾸기 전", "바꾼 뒤", "변화"])
        for r in rows:
            w.writerow([*r, r[2] - r[1]])
            print(*r, r[2] - r[1], sep="\t")
    top = sorted(((d["count"], h, t, d["films"]) for h, t, r, d in after.edges(keys=True, data=True) if r == "WORKED_WITH"), reverse=True)
    print("2편 이상", sum(c >= 2 for c, *_ in top), "/", len(top))
    for x in top[:12]:
        print(*x, sep="\t")
