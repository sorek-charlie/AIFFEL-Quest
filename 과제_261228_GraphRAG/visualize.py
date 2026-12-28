"""바꾸기 전과 후의 그래프를 같은 시작 노드, 같은 반경, 같은 노드 상한으로 그린다."""
import csv, sys
from collections import Counter, deque
from pathlib import Path

from pyvis.network import Network

from build_graph import build

ROOT = Path(__file__).parent
START, RADIUS, MAX_NODES = "김지운", 1, 60
COLOR = {"Person": "#4C78A8", "Film": "#F2A541", "Award": "#B07AA1", "Genre": "#59A14F",
         "Theme": "#9C9C9C", "Location": "#8CB4A5", "Organization": "#C98F7A"}


def around(g, start, radius=RADIUS, max_nodes=MAX_NODES):
    """시작 노드에서 엣지 방향을 가리지 않고 너비 우선으로 넓힌다. 상한을 넘으면 멈춘다."""
    seen, queue = {start: 0}, deque([start])
    while queue:
        n = queue.popleft()
        if seen[n] == radius:
            continue
        for m in sorted(set(g.successors(n)) | set(g.predecessors(n))):
            if m not in seen and len(seen) < max_nodes:
                seen[m] = seen[n] + 1
                queue.append(m)
    return g.subgraph(seen)


def draw(sub, start, height="640px"):
    net = Network(height=height, width="100%", directed=True, cdn_resources="in_line", bgcolor="#ffffff", font_color="#222222")
    for n, d in sub.nodes(data=True):
        net.add_node(n, label=n, title=f"{d['type']}: {n}", color="#E45756" if n == start else COLOR[d["type"]], size=26 if n == start else 14)
    for h, t, r, d in sub.edges(keys=True, data=True):
        if r == "WORKED_WITH":                         # 바꾼 관계: 빨강, 함께한 횟수만큼 굵게
            net.add_edge(h, t, color="#D62728", width=1.5 + 2.5 * (d["count"] - 1), label=str(d["count"]) if d["count"] > 1 else "",
                         title=f"WORKED_WITH {d['count']}편: {', '.join(d['films'])}")
        else:
            net.add_edge(h, t, color="#B8BEC6", width=1, title=r)
    net.set_options('{"layout":{"randomSeed":7},"nodes":{"font":{"size":18}},"edges":{"font":{"size":22,"color":"#D62728","strokeWidth":5}},'
                    '"physics":{"barnesHut":{"springLength":170,"avoidOverlap":0.3},"stabilization":{"iterations":400}}}')
    return net


def triples_graph(triples, g):
    """조회한 삼중항만 담은 그래프 (데모 화면용)"""
    return g.edge_subgraph([(h, t, r) for h, r, t, *_ in triples])


if __name__ == "__main__":
    start = sys.argv[1] if len(sys.argv) > 1 else START
    before, after, _ = build()
    subs = {"before": around(before, start), "after": around(after, start)}
    for name, sub in subs.items():
        (ROOT / "output" / f"{name}.html").write_text(draw(sub, start).generate_html(), encoding="utf-8")
    cb, ca = [Counter(r for *_, r in s.edges(keys=True)) for s in subs.values()]
    rows = [("노드", *[s.number_of_nodes() for s in subs.values()]), ("엣지", *[s.number_of_edges() for s in subs.values()])]
    rows += [(r, cb[r], ca[r]) for r in sorted(cb | ca)]
    with open(ROOT / "output" / "counts_view.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow([f"{start} 반경 {RADIUS}, 노드 상한 {MAX_NODES}", "바꾸기 전", "바꾼 뒤"])
        w.writerows(rows)
    for r in rows:
        print(*r, sep="\t")
