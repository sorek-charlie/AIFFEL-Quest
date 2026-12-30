"""실행 기록(output/) → 과제제출/과제결과00~07 HTML + REPORT.md

  python make_report.py

실행 기록이 규칙 모드(MOCK_LLM=1)로 만든 것이면 모든 쪽 위에 '실제 결과 아님' 띠를 붙인다.
과제제출/judgments.json 이 있으면 '직접 읽고 내린 판단'과 회고에 그 글을 넣는다(결과물을 읽은 사람이 쓴다).
과제제출/img/*.png 가 있으면 데모 화면 쪽에 넣는다.
"""
import html
import json
import re
import statistics
from collections import Counter, defaultdict

import config as C

SUB = C.ROOT / "과제제출"
IMG = SUB / "img"
E = html.escape

PAGES = [
    ("00", "목차와 채점 기준"),
    ("01", "주제와 판별 질문"),
    ("02", "분업 구조 표"),
    ("03", "에이전트 팀 구조"),
    ("04", "점검과 종합"),
    ("05", "단일 에이전트 비교 평가"),
    ("06", "데모 화면"),
    ("07", "회고"),
]
TITLE = "침출수 처리 특허 매트릭스 에이전트 팀"
SUBTITLE = "Leachate Treatment Patent Matrix Builder — 오케스트레이터-워커 에이전트 팀"
SIZE_ORDER = ["작음", "중간", "큼"]


def fname(no, title):
    return f"과제결과{no}_{title}.html"


# ── 데이터 모으기 ────────────────────────────────────────────────
def load():
    inputs = json.loads((C.DATA / "inputs.json").read_text(encoding="utf-8"))
    stats_p = C.DATA / "corpus_stats.json"
    stats = json.loads(stats_p.read_text(encoding="utf-8")) if stats_p.exists() else {}
    from compare import report
    cmp = report() if C.RUNS.exists() else {"runs": [], "mean": {}, "metrics": []}
    runs = {}
    for f in sorted(C.RUNS.glob("*.json")) if C.RUNS.exists() else []:
        m = re.match(r"(.+)_(team|single)_(\d+)$", f.stem)
        if m and not f.name.startswith("live_"):
            runs[(m.group(1), m.group(2), int(m.group(3)))] = json.loads(f.read_text(encoding="utf-8"))
    jp = SUB / "judgments.json"
    judg = json.loads(jp.read_text(encoding="utf-8")) if jp.exists() else {}
    imgs = sorted(p.name for p in IMG.glob("*.png")) if IMG.exists() else []
    return inputs, stats, cmp, runs, judg, imgs


def fmt(x, nd=3):
    if x is None:
        return "—"
    if isinstance(x, float):
        if x.is_integer():
            return f"{int(x):,}"
        return f"{x:,.{nd}f}".rstrip("0").rstrip(".")
    if isinstance(x, int):
        return f"{x:,}"
    return E(str(x))


def pct(x):
    return "—" if x is None else f"{round(x * 100)}%"


# ── 공통 틀 ──────────────────────────────────────────────────────
CSS = """
:root{--ink:#191919;--ink2:#5f5f66;--line:#d8d8de;--hair:#ececf0;--bg:#fff;--bg2:#f6f6f8;--accent:#0a66d0;--team:#257de0;--single:#f47230;
--ok:#1d7d3f;--okbg:#e7f5ec;--bad:#b3261e;--badbg:#fdecea;--warn:#8a5a00;--warnbg:#fff4dc;
--font:"Pretendard Variable",Pretendard,-apple-system,"Apple SD Gothic Neo","Malgun Gothic",system-ui,sans-serif}
*{box-sizing:border-box}
body{margin:0;background:var(--bg2);color:var(--ink);font:15.5px/1.7 var(--font);letter-spacing:-.01em;word-break:keep-all;overflow-wrap:anywhere}
a{color:var(--accent)}
nav.pages{position:sticky;top:0;z-index:3;background:rgba(255,255,255,.92);backdrop-filter:blur(12px);border-bottom:1px solid var(--hair);padding:8px 20px;display:flex;gap:4px;flex-wrap:wrap;font-size:13px}
nav.pages a{padding:4px 10px;border-radius:999px;text-decoration:none;color:var(--ink2);font-weight:600}
nav.pages a.on{background:var(--ink);color:#fff}
main{max-width:1180px;margin:0 auto;padding:28px 22px 60px}
header.doc h1{font-size:30px;line-height:1.3;margin:0 0 4px;letter-spacing:-.03em}
header.doc p{margin:0;color:var(--ink2)}
.banner{background:var(--warnbg);color:var(--warn);border:1px solid #f0d9a8;border-radius:12px;padding:12px 16px;margin:16px 0;font-weight:600}
.banner.real{background:var(--okbg);color:var(--ok);border-color:#bfe3cb}
section{background:#fff;border-radius:16px;padding:20px 24px;margin:16px 0}
h2{font-size:21px;margin:0 0 10px;letter-spacing:-.02em}
h3{font-size:16.5px;margin:18px 0 6px}
p{margin:6px 0}
table{border-collapse:collapse;width:100%;font-size:14px;margin:8px 0}
th,td{border-bottom:1px solid var(--hair);padding:7px 9px;text-align:left;vertical-align:top}
thead th{background:var(--bg2);font-size:13px;color:var(--ink2)}
td.n,th.n{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}
td.win{background:var(--okbg);font-weight:700}
.wrap{overflow:auto;max-height:640px;border:1px solid var(--hair);border-radius:10px}
.wide table{min-width:1500px}.inputs td:nth-child(-n+4){white-space:nowrap}.inputs td:nth-child(5){min-width:340px}.wide td:nth-child(-n+3),.wide th:nth-child(-n+3){white-space:nowrap}
th{white-space:nowrap}
.wrap table{margin:0}.wrap thead th{position:sticky;top:0}
.box{background:var(--bg2);border-radius:12px;padding:12px 14px;margin:8px 0}
.quote{border-left:4px solid var(--accent);background:var(--bg2);padding:10px 14px;border-radius:0 10px 10px 0;margin:8px 0;white-space:pre-wrap}
.quote.md{white-space:normal}.quote.md h4{margin:14px 0 4px;font-size:15px}.quote.md p{margin:4px 0}.quote.md table{margin:6px 0 10px;font-size:13px;background:#fff}.quote.md .li{margin:2px 0}
.tag{display:inline-block;font-size:12px;font-weight:700;border-radius:999px;padding:1px 9px;background:var(--hair);color:var(--ink2);margin-right:4px}
.tag.ok{background:var(--okbg);color:var(--ok)}.tag.bad{background:var(--badbg);color:var(--bad)}.tag.warn{background:var(--warnbg);color:var(--warn)}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px;margin:10px 0}
.kpi{background:var(--bg2);border-radius:12px;padding:12px 14px}
.kpi b{display:block;font-size:24px;letter-spacing:-.02em;font-variant-numeric:tabular-nums}
.kpi span{color:var(--ink2);font-size:13px}
.legend{display:flex;gap:16px;font-size:13px;color:var(--ink2);margin:6px 0}
.legend i{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:6px;vertical-align:-1px}
.charts{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:14px}
.chart{border:1px solid var(--hair);border-radius:12px;padding:10px 12px}
.chart h4{margin:0 0 4px;font-size:14px}.chart p{font-size:12.5px;color:var(--ink2);margin:0 0 6px}
.bars{display:grid;grid-template-columns:44px 1fr;gap:4px 8px;align-items:center;font-size:12.5px}
.bars .g{color:var(--ink2)}
.pair{display:flex;flex-direction:column;gap:2px}
.bar{position:relative;height:14px;display:flex;align-items:center}
.bar i{display:block;height:12px;border-radius:0 4px 4px 0;min-width:2px}
.bar span{margin-left:6px;color:var(--ink);font-variant-numeric:tabular-nums}
.bar.t i{background:var(--team)}.bar.s i{background:var(--single)}
.tl{display:grid;grid-template-columns:90px 1fr 60px;gap:6px;align-items:center;font-size:12.5px;margin:2px 0}
.tl .b{position:relative;height:14px;background:var(--bg2);border-radius:5px}
.tl .b i{position:absolute;top:0;bottom:0;border-radius:5px;background:var(--team)}
.tl.c .b i{background:#191919}.tl.r .b i{background:#c77700}
figure{margin:12px 0}figure img{width:100%;border:1px solid var(--hair);border-radius:12px}
figcaption{font-size:13px;color:var(--ink2);margin-top:4px}
.mermaid{background:#fff;border:1px solid var(--hair);border-radius:12px;padding:10px}
ul{margin:6px 0;padding-left:22px}li{margin:3px 0}
footer{color:var(--ink2);font-size:12.5px;text-align:center;margin-top:24px}
@media print{nav.pages{display:none}body{background:#fff}section{padding:8px 0}}
"""


def page(no, title, body, mock, extra_head=""):
    nav = "".join(f'<a href="{E(fname(n, t))}" class="{"on" if n == no else ""}">{n} {E(t)}</a>' for n, t in PAGES)
    banner = ('<div class="banner">규칙 모드(MOCK) 시험 결과입니다. LLM을 쓰지 않고 규칙으로 흉내 내 그래프·상한·점검·화면이 끝까지 도는지만 확인한 값이라, '
              '비교 수치는 실제 성능이 아닙니다. 올바른 OPENAI_API_KEY 로 실행_비교.bat 을 돌리면 이 쪽이 실제 결과로 다시 만들어집니다.</div>'
              if mock else '<div class="banner real">실제 LLM(OpenAI API) 실행 기록으로 만든 쪽입니다.</div>')
    return f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>과제결과{no} {E(title)} · {E(TITLE)}</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/pretendard@1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.css">
<style>{CSS}</style>{extra_head}</head><body>
<nav class="pages" aria-label="과제결과 쪽">{nav}</nav>
<main><header class="doc"><p>{E(SUBTITLE)}</p><h1>과제결과{no} · {E(title)}</h1></header>{banner}{body}
<footer>모두의강의 · 에이전트 팀 꾸리기 노드05 [프로젝트] 나만의 에이전트 팀 만들기 · make_report.py 로 실행 기록에서 자동 생성</footer></main></body></html>"""


def md_html(src):
    """최종 답의 마크다운(제목·표·목록·굵게)을 HTML로. 먼저 이스케이프한다."""
    inl = lambda t: re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", E(t))
    is_row = lambda l: bool(re.match(r"^\s*\|.*\|\s*$", l))
    is_sep = lambda l: bool(re.match(r"^\s*\|[\s:|-]+\|\s*$", l))
    cells = lambda r: [inl(c.strip()) for c in r.strip().strip("|").split("|")]
    L, out, i = str(src or "").splitlines(), [], 0
    while i < len(L):
        if is_row(L[i]):
            rows = []
            while i < len(L) and is_row(L[i]):
                rows.append(L[i]); i += 1
            rows = [r for r in rows if not is_sep(r)]
            if rows:
                out.append("<table><thead><tr>" + "".join(f"<th>{c}</th>" for c in cells(rows[0])) + "</tr></thead><tbody>"
                           + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in cells(r)) + "</tr>" for r in rows[1:]) + "</tbody></table>")
            continue
        l = L[i]; i += 1
        m = re.match(r"^#{1,4}\s+(.*)$", l)
        if m:
            out.append(f"<h4>{inl(m.group(1))}</h4>")
        elif re.match(r"^\s*[-*]\s+", l):
            out.append(f"<div class='li'>• {inl(re.sub(r'^\s*[-*]\s+', '', l))}</div>")
        elif l.strip():
            out.append(f"<p>{inl(l)}</p>")
    return "".join(out)


def table(head, rows, num_cols=(), cls=""):
    h = "".join(f'<th class="{"n" if i in num_cols else ""}">{E(x)}</th>' for i, x in enumerate(head))
    b = "".join("<tr>" + "".join(f'<td class="{"n" if i in num_cols else ""}">{c}</td>' for i, c in enumerate(r)) + "</tr>" for r in rows)
    return f'<div class="{cls}"><table><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table></div>'


# ── 계산 ────────────────────────────────────────────────────────
def per_input(cmp):
    m = cmp.get("mean", {})
    return {k: v for k, v in m.items()}


HIGHER = {"relevant", "ref_found", "ref_precision", "evidence_ok", "number_ok", "filled", "summary_num_ok"}
LOWER = {"tokens", "cost", "seconds"}


def winner(key, t, s):
    if t is None or s is None or t == s:
        return "tie"
    if key in HIGHER:
        return "team" if t > s else "single"
    if key in LOWER:
        return "team" if t < s else "single"
    return "tie"


def size_means(inputs, mean, keys):
    out = {}
    for sz in SIZE_ORDER:
        ids = [i["id"] for i in inputs if i["size"] == sz and i["id"] in mean]
        row = {}
        for k in keys:
            for sysn in ("team", "single"):
                vals = [mean[i].get(sysn, {}).get(k) for i in ids]
                vals = [v for v in vals if isinstance(v, (int, float))]
                row[(k, sysn)] = round(statistics.mean(vals), 3) if vals else None
        out[sz] = (len(ids), row)
    return out


def chart(title, note, key, sm, unit=""):
    vals = [v for n, row in sm.values() for (k, _), v in row.items() if k == key and v is not None]
    top = max(vals) if vals else 1
    top = top or 1
    rows = ""
    for sz in SIZE_ORDER:
        n, row = sm[sz]
        if not n:
            continue
        t, s = row.get((key, "team")), row.get((key, "single"))
        cv = lambda v: fmt(round(v)) if isinstance(v, (int, float)) and abs(v) >= 100 else fmt(v)  # 막대 옆 글자가 넘치지 않게
        rows += (f'<div class="g">{sz}<br><small>{n}건</small></div><div class="pair">'
                 f'<div class="bar t" title="팀 · {sz} · {fmt(t)}{unit}"><i style="width:{(t or 0) / top * 82:.1f}%"></i><span>{cv(t)}{unit}</span></div>'
                 f'<div class="bar s" title="단일 · {sz} · {fmt(s)}{unit}"><i style="width:{(s or 0) / top * 82:.1f}%"></i><span>{cv(s)}{unit}</span></div></div>')
    return f'<div class="chart"><h4>{E(title)}</h4><p>{E(note)}</p><div class="bars">{rows}</div></div>'


def run_plan(inputs, runs):
    """실제로 돌린 입력과 횟수를 글로 (준비만 하고 돌리지 않은 입력도 밝힌다)."""
    cnt = Counter(k[0] for k in runs if k[1] == "team")
    core = [i for i in inputs if i.get("set", "core") == "core"]
    demo = [i for i in inputs if i.get("set", "core") != "core"]
    ran_core = [i for i in core if cnt.get(i["id"])]
    ran_demo = [i for i in demo if cnt.get(i["id"])]
    parts = []
    if ran_core:
        parts.append(f"핵심 입력 {len(ran_core)}개 × {max(cnt[i['id']] for i in ran_core)}회")
    if ran_demo:
        parts.append(f"추가 데모 입력 {len(ran_demo)}개 × {max(cnt[i['id']] for i in ran_demo)}회")
    txt = ", ".join(parts) or "아직 실행 기록 없음"
    left = len(demo) - len(ran_demo)
    if left:
        txt += f" (추가 데모 입력 {left}개는 data/inputs.json에 만들어 두었고 이번에는 실제 실행하지 않았다 — 실행_비교.bat --set demo 로 돌릴 수 있다)"
    return txt


def team_runs(runs):
    return {k: v for k, v in runs.items() if k[1] == "team"}


# ── 쪽마다 ───────────────────────────────────────────────────────
def p00(ctx):
    inputs, stats, cmp, runs, judg, imgs, mock = ctx
    tr = team_runs(runs)
    core = [i for i in inputs if i.get("set", "core") == "core"]
    core_runs = Counter(k[0] for k in tr if k[0] in {i["id"] for i in core})
    def failed(rec):
        # 끝까지 실패한 실행만 센다. 워커 오류를 점검 단계가 다시 맡겨 회복한 경우는 실패가 아니다
        if rec.get("system") == "single":
            return bool(rec.get("single", {}).get("error")) or not rec.get("final", {}).get("matrix")
        last = {}
        for w in sorted(rec.get("workers", []), key=lambda w: w.get("attempt", 1)):
            last[w.get("tid")] = w
        return any(w.get("error") for w in last.values()) or not rec.get("final", {}).get("matrix")
    errors = [k for k, r in runs.items() if failed(r)]
    recovered = sum(1 for r in tr.values() for w in r.get("workers", []) if w.get("error"))
    tot_tok = sum(r["tokens"] for r in cmp.get("runs", []))
    tot_cost = sum(r["cost"] or 0 for r in cmp.get("runs", []))
    n_inputs = len({k[0] for k in runs})
    c1 = bool(tr) and not errors and bool(imgs)
    c3 = len([i for i in core if core_runs.get(i["id"], 0) >= 2]) >= 3 and bool(judg.get("inputs"))

    def st(ok, partial=False):
        return '<span class="tag ok">충족</span>' if ok else ('<span class="tag warn">실제 실행 후 충족</span>' if partial else '<span class="tag bad">미충족</span>')
    crit = [
        ("엔드투엔드 구동 및 제출물의 완결성",
         f"데모 화면에 입력을 넣으면 기획→워커(동시)→점검→종합이 끝까지 돌고, 화면에 워커마다 받은 과제와 돌려준 결과가 보인다. 실행 기록 {len(runs)}개, 끝까지 실패한 실행 {len(errors)}개(워커 오류 {recovered}건은 점검 단계가 다시 맡겨 회복), 화면 캡처 {len(imgs)}장, REPORT.md 있음.",
         st(c1 and not mock, c1), "06"),
        ("분업 구조 설계의 타당성",
         "판별 질문 3개를 입력 근거로 답하고, 나누는 기준·워커가 읽는 것과 돌려주는 것·코드로 막는 것·점검 기준을 표로 정리했다. 워커는 LangGraph Send로 동시에 실행되고, 호출 상한(ToolCallLimitMiddleware)과 다시 맡기기 상한(MAX_REDO=1)이 코드에 있다.",
         st(True), "02"),
        ("단일 에이전트 비교와 판단",
         f"같은 모델·도구·호출 예산의 단일 에이전트와 입력 {n_inputs}개(핵심 {len(core)}개는 {max(core_runs.values() or [0])}회씩)로 비교했다. 지표마다 고른 이유를 적었고, 결과물을 직접 읽은 판단은 {'적었다' if judg.get('inputs') else '실제 실행 뒤 적는다'}.",
         st(c3 and not mock, bool(runs)), "05"),
    ]
    rows = [[f"<b>{E(a)}</b>", E(b), s, f'<a href="{E(fname(p, dict(PAGES)[p]))}">과제결과{p}</a>'] for a, b, s, p in crit]
    body = f"""<section><h2>한눈에</h2>
<p>국내 침출수 특허 {fmt(stats.get('patents'))}건(공보 {fmt(stats.get('pages'))}쪽, 공백 뺀 {fmt(stats.get('chars_no_space'))}자)을 코디네이터가 처리 방식별로 나누고,
워커들이 동시에 맡은 특허만 읽어 운전 조건·제거율 표를 채운 뒤, 코드가 근거 문장과 숫자를 원문과 대조하고 코디네이터가 하나의 답으로 묶는다.
같은 도구와 같은 호출 예산을 준 단일 에이전트와 입력 {n_inputs}개로 비교했다.</p>
<div class="kpis"><div class="kpi"><b>{n_inputs}</b><span>비교한 입력(데모 케이스)</span></div><div class="kpi"><b>{len(runs)}</b><span>실행 기록(팀+단일)</span></div>
<div class="kpi"><b>{fmt(tot_tok)}</b><span>쓴 토큰 합계</span></div><div class="kpi"><b>${tot_cost:,.2f}</b><span>추정 비용 합계</span></div></div></section>
<section><h2>채점 기준과 충족 근거</h2>{table(["기준", "이렇게 충족", "상태", "자세히"], rows)}</section>
<section><h2>쪽 목록</h2><ul>{''.join(f'<li><a href="{E(fname(n, t))}">과제결과{n} · {E(t)}</a></li>' for n, t in PAGES[1:])}</ul>
<p>저장소의 코드: graph.py(기획·워커·점검·종합), baseline.py(단일 에이전트), compare.py(지표 계산과 비교), app.py(데모 화면), data/inputs.json(입력과 사람이 나눠 본 분업), output/(실행 기록), REPORT.md.</p></section>"""
    return body


def p01(ctx):
    inputs, stats, cmp, runs, judg, imgs, mock = ctx
    tr = team_runs(runs)
    ntasks = defaultdict(list)
    outsiders = 0
    for (iid, _, _), r in tr.items():
        ntasks[iid].append(len(r.get("tasks", [])))
        outsiders += sum(len(v.get("outsiders", [])) for v in r.get("reviews", []))
    by = {i["id"]: i for i in inputs}
    var_txt = ", ".join(f"{E(by[i]['label'])} {'/'.join(map(str, v))}개" for i, v in list(ntasks.items())[:8]) or "실행 뒤 채워짐"
    small = [i for i in inputs if i["size"] == "작음"]
    small_tasks = [n for i in small for n in ntasks.get(i["id"], [])]
    redo = sum(1 for r in tr.values() for v in r.get("reviews", []) if v.get("redo"))
    dup = 0
    for r in tr.values():
        ids = [row["patent_id"] for w in r.get("workers", []) for row in w.get("rows", [])]
        dup += len(ids) - len(set(ids))
    tok_est = round((stats.get("chars_no_space") or 0) / 1.4 / 1e4)
    q = [
        ("나눌 일의 개수와 내용이 입력마다 달라지나요?", "예",
         f"코디네이터가 만든 과제 수가 입력마다 다르다: {var_txt}. 특허 한두 건짜리 작은 입력은 과제 {('·'.join(map(str, sorted(set(small_tasks)))) or '1')}개로 끝난다. 나누는 기준도 산화 방식·막 종류·측정 장치처럼 질문에 따라 바뀐다."),
        ("나눈 일끼리 서로의 결과를 보지 않고 할 수 있나요?", "예",
         f"워커는 맡은 특허 묶음만 읽는다(read_patents가 맡지 않은 번호는 거절). 다른 워커가 맡은 범위는 제목만 받는다. 맡지 않은 특허를 행으로 낸 경우: {outsiders}건."),
        ("워커의 결과를 점검하고 하나로 묶는 단계가 따로 필요한가요?", "예",
         f"근거 문장·숫자를 원문과 대조해야 하고(다시 맡긴 과제 {redo}건), 같은 특허가 두 워커에서 나오면 하나로 합쳐야 하며(겹친 행 {dup}건), 운전 조건 범위는 여러 워커의 행을 모아야 계산된다."),
    ]
    rows = [[f"<b>{E(a)}</b>", f'<span class="tag ok">{b}</span>', E(c)] for a, b, c in q]
    inrows = []
    from compare import reference
    for i in inputs:
        ran = any(k[0] == i["id"] for k in runs)
        inrows.append([E(i["id"]), E(i["label"]), E(i["size"]), E(("핵심" if i.get("set", "core") == "core" else "추가") + ("" if ran else " · 미실행")), E(i["question"]),
                       fmt(len(reference(i))), E(" / ".join(i.get("human_split", [])))])
    sec = stats.get("sections_found", {})
    body = f"""<section><h2>주제</h2>
<div class="quote">나는 (침출수 처리 시설을 설계·운영하는 환경 엔지니어)의 (침출수 처리 특허 조사)를 에이전트 팀에 맡긴다.
코디네이터는 이 일을 (처리 방식 — 전해·고도산화·막분리·생물·감시 제어 등)을 기준으로 나누고, 워커는 각자 (맡은 특허들의 운전 조건·제거율 표 행)을 만든다.</div>
<p>결과물은 보고서가 아니라 <b>특허별 운전 조건 매트릭스(표)</b>와, 원문 숫자로 확인된 <b>운전 조건 범위</b>, 그리고 표에 있는 숫자만 쓴 짧은 답이다. 침출수 저감 시뮬레이터에 넣을 전압·전류밀도·체류시간·pH 후보를 찾는 데 쓴다.</p></section>
<section><h2>데이터: 가지고 있는 문서의 분량을 먼저 셌다</h2>
{table(["항목", "값"], [["특허 공보", f"{fmt(stats.get('patents'))}건 (등록공보 671 · 공개공보 329)"], ["쪽수", f"{fmt(stats.get('pages'))}쪽"],
                        ["글자 수 (공백 제외)", f"{fmt(stats.get('chars_no_space'))}자 ≈ 약 {tok_est}만 토큰 — 모델 하나의 컨텍스트에 들어가지 않는다"],
                        ["부분을 찾은 특허", f"청구항 {fmt(sec.get('claims'))} · 효과 {fmt(sec.get('effects'))} · 실시예 {fmt(sec.get('embodiment'))} · 도면 설명 {fmt(sec.get('drawings'))}"],
                        ["운전 조건 숫자 문장이 있는 특허", f"{fmt(stats.get('with_conditions'))}건"],
                        ["출처와 무결성", "KIPRIS 검색 결과에서 선별, PDF는 Google Patents 535 · KIPRIS Plus 465. CSV의 SHA256과 PDF 1,000개 모두 일치"]])}
<p>글자 수가 컨텍스트를 크게 넘으므로 '나눠 읽을 이유'가 분명하다. 공보 PDF는 LLM 없이 코드(build_corpus.py)로 청구항·효과·실시예·도면 설명·운전 조건 문장으로 미리 나눠 두었다.</p></section>
<section><h2>판별 질문 세 개</h2>{table(["판별 질문", "답", "입력으로 본 근거"], rows)}</section>
<section><h2>만들어 둔 입력 {len(inputs)}개와 사람이 나눠 본 분업</h2>
<p>실제로 돌린 것: {E(run_plan(inputs, runs))}. 작은 입력(특허 한두 건)은 나누지 않아도 되는 경우로 일부러 넣었다. 참조 집합은 청구항·요약 키워드로 코드가 미리 만든 '관련 특허' 목록이다.</p>
{table(["id", "이름", "크기", "구분", "질문", "참조 집합", "사람이 나눈 분업"], inrows, num_cols=(5,), cls="wrap inputs")}</section>"""
    return body


def p02(ctx):
    rows = [
        ["나누는 기준", "처리 방식(전해 산화, 오존·자외선·펜톤, 막분리, 생물학적 처리, 감시·자동 제어, 매립지 구조 등). 코디네이터가 검색어 2~4개로 후보 60건을 모은 뒤 질문과 관계없는 후보를 빼고, 방식이 비슷한 특허끼리 과제로 묶는다."],
        ["워커가 읽는 것", f"질문, 자기 과제의 지시, 맡은 특허 번호와 제목(최대 {C.MAX_PATENTS_PER_TASK}건), 다른 워커가 맡은 과제 이름. 특허 본문은 read_patents 도구로 필요한 부분만(운전 조건 문장, 청구항, 효과, 실시예, 도면 설명) 읽는다."],
        ["워커가 돌려주는 것", "구조화 출력 WorkerOut: 특허마다 한 행 — 관련 여부, 처리 방식, 공정 순서, 운전 조건(항목·값·단위), 대상 물질·결과, 원문 근거 문장(40~120자 그대로), 근거 위치, 찾지 못한 항목 + 메모 한 줄."],
        ["코드로 막는 것", f"과제 {C.MAX_TASKS}개까지, 과제당 특허 {C.MAX_PATENTS_PER_TASK}건까지(넘으면 코드가 쪼갬), 후보 밖·중복 번호 제거, 워커 한 명의 read_patents {C.WORKER_READ_LIMIT}번까지(ToolCallLimitMiddleware), 한 번에 {C.READ_BATCH}건·부분당 {C.SECTION_CHARS}자, 다시 맡기기 과제마다 {C.MAX_REDO}번까지, 맡지 않은 특허 읽기 거절."],
        ["점검 기준", f"근거 문장이 원문에 없는 행이 {round(C.REDO_QUOTE_FAIL * 100)}%를 넘거나, 원문에 없는 숫자가 {round(C.REDO_QUOTE_FAIL * 100)}%를 넘거나, 맡은 특허 가운데 행을 돌려준 비율이 {round(C.REDO_MIN_COVERAGE * 100)}%보다 낮거나, 실행 오류가 나면 그 과제만 한 번 더 맡긴다. 모두 코드로 계산한다."],
        ["비교 대상", f"같은 도구(search_patents, read_patents)를 쓰는 에이전트 하나({C.BASELINE_MODEL}). 같은 입력 실행에서 팀이 실제로 쓴 검색·읽기 횟수를 그대로 예산으로 준다."],
    ]
    limits = [
        ["CANDIDATES", C.CANDIDATES, "코디네이터가 한 번에 훑을 수 있는 후보 수. 목록 한 줄 110자 × 60 ≈ 6,600자로 기획 프롬프트를 짧게 유지"],
        ["MAX_TASKS", C.MAX_TASKS, "동시에 띄우는 워커 수. 처리 방식 묶음은 보통 3~6개라 이보다 많으면 묶음이 쪼개져 겹침이 늘어난다"],
        ["MAX_PATENTS_PER_TASK", C.MAX_PATENTS_PER_TASK, "운전 조건 2번 + 청구항 2번 읽기(한 번 4건)로 맡은 특허를 모두 읽을 수 있는 크기"],
        ["WORKER_READ_LIMIT", C.WORKER_READ_LIMIT, "위 4번 + 모자란 부분 1번. 프롬프트가 아니라 ToolCallLimitMiddleware가 막는다"],
        ["READ_BATCH · SECTION_CHARS", f"{C.READ_BATCH} · {C.SECTION_CHARS}", "도구 결과 한 번이 약 3천 토큰을 넘지 않게"],
        ["MAX_REDO", C.MAX_REDO, "LLM에게 문제를 찾으라 하면 거의 항상 뭔가를 찾으므로 다시 맡기기는 한 번까지"],
        ["REDO_QUOTE_FAIL · REDO_MIN_COVERAGE", f"{C.REDO_QUOTE_FAIL} · {C.REDO_MIN_COVERAGE}", "근거가 셋 중 하나 넘게 틀리거나, 맡은 특허의 40% 넘게 빠지면 다시 맡김"],
    ]
    from agents import Row
    fill = {"patent_id": "맡은 특허 번호 가운데 하나 (예: KR100621650B1)",
            "conditions": "운전 조건 목록 — 항목(name)·값(value)·단위(unit). 값은 원문 숫자 그대로",
            "targets": "대상 물질과 결과 목록 — 예: CODcr 77.6% 제거, 총질소 1,510 → 185 mg/L"}
    fields = [[E(k), E(v.description or fill.get(k, ""))] for k, v in Row.model_fields.items()]
    body = f"""<section><h2>2단계 분업 구조 표</h2>{table(["정할 것", "침출수 특허 매트릭스"], [[f"<b>{E(a)}</b>", E(b)] for a, b in rows])}</section>
<section><h2>코드로 정한 상한과 그 값을 고른 이유</h2>{table(["상한", "값", "이유"], [[E(a), fmt(b) if not isinstance(b, str) else E(b), E(c)] for a, b, c in limits], num_cols=(1,))}</section>
<section><h2>워커가 돌려주는 한 행 (구조화 출력)</h2>{table(["칸", "설명"], fields)}
<p>칸을 정해 두어야 점검 단계에서 근거 문장과 숫자를 코드로 원문과 대조할 수 있다.</p></section>
<section><h2>워커 노드를 하나로 둔 이유</h2>
<p>행사 기획처럼 역할마다 도구가 다른 일이 아니라, 모든 워커가 같은 도구로 '특허를 읽고 같은 형식의 행을 채우는' 일을 한다. 그래서 워커 노드는 하나로 두고, 코디네이터가 과제마다 다른 지시(그 묶음에서 채울 운전 조건)를 넘긴다.
다른 워커가 맡은 과제 이름을 함께 넘겨 같은 특허를 두 번 읽는 일을 줄였다.</p></section>"""
    return body


MERMAID = """flowchart LR
  Q([질문]) --> P["plan · 코디네이터 (terra)<br/>검색어 2~4개 → 후보 60건 → 과제 ≤6"]
  P -- "Send × N (동시)" --> W["worker · 워커 (luna)<br/>create_agent + read_patents ≤5번"]
  W --> R{"review · 코드<br/>근거·숫자 원문 대조"}
  R -- "기준 미달 과제만<br/>Send 다시 (1번까지)" --> W
  R -- 통과 --> S["synthesize<br/>표·범위는 코드, 답은 코디네이터<br/>요약 숫자 재대조"]
  S --> A([운전 조건 매트릭스 + 범위 + 답])"""


def p03(ctx):
    inputs, stats, cmp, runs, judg, imgs, mock = ctx
    tr = team_runs(runs)
    # 워커가 가장 많고 다시 맡긴 시도도 있는 실행을 예로 든다 (동시 출발과 다시 맡기기를 한 그림에서 보이게)
    sample = max(tr.values(), key=lambda r: (len([w for w in r.get("workers", []) if w["attempt"] == 1]),
                                             any(w["attempt"] > 1 for w in r.get("workers", [])), -r["seconds"])) if tr else None
    tl = ""
    conc = ""
    if sample:
        ev = sample.get("events", [])
        t0 = ev[0]["t"] if ev else 0
        spans = {}
        for e in ev:
            if e["kind"] == "start":
                spans[e["who"]] = [e["t"] - t0, None]
            elif e["kind"] == "end" and e["who"] in spans:
                spans[e["who"]][1] = e["t"] - t0
        total = max([b for a, b in spans.values() if b] or [1])
        names = {"plan": "기획", "review": "점검", "synthesize": "종합"}
        for who, (a, b) in sorted(spans.items(), key=lambda x: x[1][0]):
            b = b or a
            cls = "c" if who in names else ("r" if who.endswith("#2") else "")
            tl += f'<div class="tl {cls}" title="{E(who)} {a:.1f}→{b:.1f}초"><span>{E(names.get(who, who))}</span><div class="b"><i style="left:{a / total * 100:.1f}%;width:{max(.6, (b - a) / total * 100):.1f}%"></i></div><span>{b - a:.1f}초</span></div>'
        ws = [w for w in sample.get("workers", []) if w["attempt"] == 1]
        if ws:
            starts = [w["start"] for w in ws]
            conc = f"<p>예: 「{E(sample['question'][:60])}…」 실행에서 워커 {len(ws)}명이 {min(starts):.1f}~{max(starts):.1f}초 사이에 함께 출발했다. 가장 오래 걸린 워커는 {max(w['end'] - w['start'] for w in ws):.1f}초, 전체는 {sample['seconds']}초.</p>"
    state = [
        ["question, run_id, t0", "입력 질문과 실행 번호, 시작 시각"],
        ["plan", "검색어, 후보 특허, 뺀 후보, 나눈 기준, 검색 횟수, 토큰"],
        ["tasks", "과제 목록: tid, 이름, 지시, 맡은 특허 번호"],
        ["results (operator.add)", "워커 결과를 이어 붙이는 목록. 다시 맡긴 결과도 덮어쓰지 않고 함께 남긴다(attempt 1·2)"],
        ["reviews (operator.add)", "워커 결과마다 점검 결과: 근거 불일치율, 숫자 불일치율, 커버율, 다시 맡길지와 이유"],
        ["redo", "이번 점검에서 다시 맡길 과제와 이유"],
        ["final", "합친 매트릭스, 운전 조건 범위, 코디네이터의 답, 요약 숫자 대조 결과, 토큰"],
    ]
    nodes = [
        ["plan", "코디네이터(gpt-5.6-terra)", "구조화 출력 2번: 검색어(Queries) → 코드가 BM25로 후보 60건 → 과제(Plan). enforce_caps가 상한을 코드로 맞춘다."],
        ["worker", "워커(gpt-5.6-luna)", "Send로 과제마다 하나씩 동시에 뜬다. create_agent + read_patents + ToolCallLimitMiddleware, 구조화 출력 WorkerOut. 받은 지시·읽기 횟수·토큰·출발/도착 시각을 남긴다."],
        ["review", "코드", "근거 문장·숫자 원문 대조, 커버율. 기준 미달 과제만 Send로 한 번 더."],
        ["synthesize", "코드 + 코디네이터", "특허 번호로 행을 합치고(근거가 맞는 쪽 우선), 운전 조건 범위를 코드로 계산. 코디네이터는 표와 범위만 보고 답을 쓰고, 코드가 답의 숫자를 다시 대조한다."],
    ]
    body = f"""<section><h2>노드와 State 흐름도</h2><pre class="mermaid">{E(MERMAID)}</pre>
{table(["노드", "누가", "하는 일"], [[f"<b>{E(a)}</b>", E(b), E(c)] for a, b, c in nodes])}</section>
<section><h2>State</h2>{table(["필드", "담는 것"], [[f"<code>{E(a)}</code>", E(b)] for a, b in state])}</section>
<section><h2>워커가 동시에 일했나 — 시간 막대</h2>{conc}<div>{tl or '<p>실행 뒤 채워짐</p>'}</div>
<p class="hint">파란 막대는 워커(첫 시도), 주황 막대는 다시 맡긴 시도, 검은 막대는 기획·점검·종합이다.</p></section>
<section><h2>모델과 실패 처리</h2><ul>
<li>판단(나누기·종합)은 큰 모델 gpt-5.6-terra, 많이 읽는 워커는 작은 모델 gpt-5.6-luna에서 출발했다.</li>
<li>워커 한 명이 실패해도(오류·빈 결과) 나머지 워커 결과는 그대로 쓰이고, 점검 단계가 그 과제만 한 번 더 맡긴다. 두 번째도 실패하면 그 과제는 빈칸으로 남기고 '빈 곳'에 적는다.</li>
<li>워커 결과에는 받은 지시, 도구 호출 횟수, 토큰, 걸린 시간을 남겨 비교 지표와 데모 화면에 그대로 쓴다.</li></ul></section>"""
    head = '<script type="module">import mermaid from "https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.esm.min.mjs";mermaid.initialize({startOnLoad:true,theme:"neutral"});</script>'
    return body, head


def p04(ctx):
    inputs, stats, cmp, runs, judg, imgs, mock = ctx
    tr = team_runs(runs)
    attempts = [v for r in tr.values() for v in r.get("reviews", [])]
    redo = [v for v in attempts if v.get("redo")]
    reasons = Counter()
    for v in redo:
        for x in v.get("reasons", []):
            if x.startswith("실행 오류"):
                key = "워커 실행 오류 — " + (x.split("RuntimeError:")[-1].strip() if "RuntimeError:" in x else x[6:60])
            elif x.startswith("근거 문장"):
                key = "근거 문장이 원문에 없음(불일치율 상한 초과)"
            elif x.startswith("맡은 특허"):
                key = "맡은 특허 중 행이 없는 것이 있음(커버율 부족)"
            elif x.startswith("원문에 없는 숫자"):
                key = "원문에 없는 숫자"
            else:
                key = x[:40]
            reasons[key] += 1
    ex = ""
    for r in tr.values():
        rv = {(v["tid"], v["attempt"]): v for v in r.get("reviews", [])}
        for v in r.get("reviews", []):
            if v.get("redo") and (v["tid"], 2) in rv:
                v2 = rv[(v["tid"], 2)]
                w2 = next((w for w in r["workers"] if w["tid"] == v["tid"] and w["attempt"] == 2), {})
                ex = (f"<p>「{E(r['question'][:50])}…」의 과제 {E(v['tid'])} ({E(w2.get('title', ''))}): 첫 시도 근거 불일치 {pct(v['quote_fail'])}, 커버 {pct(v['coverage'])} → "
                      f"다시 맡긴 뒤 근거 불일치 {pct(v2['quote_fail'])}, 커버 {pct(v2['coverage'])}.</p><div class='quote'>{E(w2.get('feedback', ''))}</div>")
                break
        if ex:
            break
    checks = [r["summary_num_ok"] for r in cmp.get("runs", []) if r["system"] == "team" and r.get("summary_num_ok") is not None]
    samp = None
    for iid in ("membrane", "oxidation", "monitoring"):
        if (iid, "team", 1) in tr:
            samp = tr[(iid, "team", 1)]; samp_id = iid; break
    sm_txt, rg = "", ""
    if samp:
        f = samp["final"]
        lab = next((i["label"] for i in inputs if i["id"] == samp_id), samp_id)
        sm_txt = f"<p>코디네이터가 워커 표와 코드가 계산한 범위만 보고 쓴 최종 답을 그대로 옮겼다 ({E(lab)} 입력, 1회차).</p><div class='quote md'>{md_html(f.get('summary', ''))}</div><p>요약 숫자 대조: {f.get('summary_check', {}).get('numbers', 0)}개 중 표·범위에 없는 숫자 {len(f.get('summary_check', {}).get('unmatched', []))}개 {E(', '.join(f.get('summary_check', {}).get('unmatched', [])))}</p>"
        rg = table(["항목", "단위", "최소", "최대", "특허 수"], [[E(g["param"]), E(g["unit"]), fmt(g["min"]), fmt(g["max"]), fmt(g["n_patents"])] for g in f.get("ranges", [])[:12]], num_cols=(2, 3, 4))
    split = [
        ["근거 문장이 원문에 그대로 있나", "코드", "공백·문장부호를 뺀 문자열로 공보 전문과 대조"],
        ["운전 조건 숫자가 원문에 있나", "코드", "값에 든 숫자가 모두 공보 전문에 있는지"],
        ["맡은 특허를 다 다뤘나 / 맡지 않은 특허를 냈나", "코드", "행의 특허 번호와 맡은 번호 비교"],
        ["같은 특허가 두 워커에서 나왔나", "코드", "특허 번호로 합치고 근거가 맞는 쪽을 남김"],
        ["운전 조건 범위", "코드", "원문 대조를 통과한 숫자만 항목·단위별 최소·최대"],
        ["질문에 대한 답의 흐름·묶음 설명", "코디네이터(LLM)", "표와 범위만 보고 쓰게 하고, 답의 숫자는 코드가 다시 대조"],
    ]
    body = f"""<section><h2>점검 기준: 코드가 보는 것과 LLM이 하는 것</h2>{table(["기준", "누가", "어떻게"], [[E(a), E(b), E(c)] for a, b, c in split])}
<p>다시 맡긴 결과는 처음 결과를 덮어쓰지 않고 State의 results에 attempt 2로 함께 남긴다. 종합은 과제마다 마지막 시도를 쓴다.</p></section>
<section><h2>점검 결과</h2><div class="kpis"><div class="kpi"><b>{len(attempts)}</b><span>점검한 워커 결과</span></div><div class="kpi"><b>{len(redo)}</b><span>다시 맡긴 과제</span></div>
<div class="kpi"><b>{pct(statistics.mean(checks)) if checks else '—'}</b><span>팀 답의 숫자 대조율(평균)</span></div></div>
{table(["다시 맡긴 이유", "건수"], [[E(k), fmt(v)] for k, v in reasons.most_common()], num_cols=(1,)) if reasons else '<p>다시 맡긴 과제가 없었다.</p>'}
<h3>다시 맡긴 예</h3>{ex or '<p>없음</p>'}</section>
<section><h2>종합 결과 예</h2>{sm_txt or '<p>실행 뒤 채워짐</p>'}<h3>운전 조건 범위 (코드 계산)</h3>{rg}</section>"""
    return body


def p05(ctx):
    inputs, stats, cmp, runs, judg, imgs, mock = ctx
    mean = cmp.get("mean", {})
    metrics = cmp.get("metrics", [])
    keys = [m["key"] for m in metrics]
    sm = size_means(inputs, mean, keys)
    charts = "".join([
        chart("관련 특허 행 수", "많을수록 폭이 넓다", "relevant", sm),
        chart("근거 문장 실재율", "근거 문장이 공보 원문에 그대로 있는 비율", "evidence_ok", sm),
        chart("토큰(입력+출력)", "적을수록 싸다", "tokens", sm),
        chart("걸린 시간(초)", "워커가 동시에 일한 효과", "seconds", sm, "초"),
    ])
    wins = {k: Counter() for k in keys}
    by_size = {sz: Counter() for sz in SIZE_ORDER}
    for i in inputs:
        a = mean.get(i["id"])
        if not a:
            continue
        for k in keys:
            w = winner(k, a.get("team", {}).get(k), a.get("single", {}).get(k))
            wins[k][w] += 1
            if k in ("relevant", "evidence_ok", "number_ok", "filled"):
                by_size[i["size"]][w] += 1
    wrows = [[E(m["label"]), fmt(wins[m["key"]]["team"]), fmt(wins[m["key"]]["single"]), fmt(wins[m["key"]]["tie"]), E(m["why"])] for m in metrics]
    show = ["relevant", "ref_found", "evidence_ok", "number_ok", "filled", "tokens", "seconds"]
    lab = {m["key"]: m["label"] for m in metrics}
    rows = []
    by = {i["id"]: i for i in inputs}
    for i in inputs:
        a = mean.get(i["id"])
        if not a:
            continue
        t, s = a.get("team", {}), a.get("single", {})
        cells = [E(i["id"]), E(i["label"]), E(i["size"])]
        for k in show:
            w = winner(k, t.get(k), s.get(k))
            cells += [f'<span style="{"font-weight:700" if w == "team" else ""}">{fmt(t.get(k))}</span>', f'<span style="{"font-weight:700" if w == "single" else ""}">{fmt(s.get(k))}</span>']
        j = judg.get("inputs", {}).get(i["id"], {})
        cells.append(E({"team": "팀", "single": "단일", "tie": "비슷"}.get(j.get("better"), "—")))
        rows.append(cells)
    head = ["id", "입력", "크기"] + [f"{lab[k]} ({x})" for k in show for x in ("팀", "단일")] + ["읽고 판단"]
    jrows = [[E(by[k]["label"]) if k in by else E(k), E({"team": "팀", "single": "단일", "tie": "비슷"}.get(v.get("better"), "—")), E(v.get("why", ""))] for k, v in judg.get("inputs", {}).items()]
    cond = [
        ["모델", f"팀: 코디네이터 {cmp.get('models', {}).get('coordinator', C.BIG_MODEL)} · 워커 {cmp.get('models', {}).get('worker', C.SMALL_MODEL)} / 단일: {cmp.get('models', {}).get('single', C.BASELINE_MODEL)} (팀의 큰 모델을 줘 단일 쪽에 불리하지 않게)"],
        ["도구", "search_patents(BM25, 15건), read_patents(최대 4건, 부분 선택) — 팀과 같은 함수"],
        ["호출 예산", "같은 입력 실행에서 팀이 실제로 쓴 검색 횟수와 읽기 횟수(다시 맡긴 것 포함)를 그대로. ToolCallLimitMiddleware로 도구마다 막는다"],
        ["입력과 반복", run_plan(inputs, runs) + " — 실행마다 결과가 달라지므로 핵심은 두 번씩"],
        ["같은 채점", "두 구조 모두 최종 표를 같은 코드(build_matrix)로 원문 대조하고 같은 지표로 센다"],
    ]
    overall = judg.get("overall", "")
    body = f"""<section><h2>공정한 비교를 위해 똑같이 준 것</h2>{table(["항목", "내용"], [[E(a), E(b)] for a, b in cond])}</section>
<section><h2>지표와 고른 이유</h2>{table(["지표", "왜 보나"], [[E(m["label"]), E(m["why"])] for m in metrics])}</section>
<section><h2>입력 크기별 평균</h2><div class="legend"><span><i style="background:var(--team)"></i>에이전트 팀</span><span><i style="background:var(--single)"></i>단일 에이전트</span></div>
<div class="charts">{charts}</div><p class="hint">막대에 마우스를 올리면 값이 나온다. 아래 표가 같은 값의 표 보기다.</p>
{table(["크기", "입력 수"] + [f"{lab.get(k, k)} ({x})" for k in ("relevant", "evidence_ok", "tokens", "seconds") for x in ("팀", "단일")],
       [[E(sz), fmt(sm[sz][0])] + [fmt(sm[sz][1].get((k, x))) for k in ("relevant", "evidence_ok", "tokens", "seconds") for x in ("team", "single")] for sz in SIZE_ORDER if sm[sz][0]], num_cols=tuple(range(1, 10)))}</section>
<section><h2>지표마다 어느 쪽이 나았나 (입력 {len(mean)}개)</h2>{table(["지표", "팀 우세", "단일 우세", "같음", "왜 보나"], wrows, num_cols=(1, 2, 3))}
<p>품질 지표(관련 행·근거·숫자·채움률) 기준 크기별 우세: {' · '.join(f"{sz} 팀 {by_size[sz]['team']} / 단일 {by_size[sz]['single']}" for sz in SIZE_ORDER)}</p></section>
<section><h2>입력별 결과 (실행 평균)</h2><p>굵은 값이 더 나은 쪽.</p>{table(head, rows, num_cols=tuple(range(3, 3 + 2 * len(show))), cls="wrap wide")}</section>
<section><h2>결과물을 직접 읽고 내린 판단</h2>{('<div class="quote">' + E(overall) + '</div>') if overall else ''}
{table(["입력", "더 나은 쪽", "이유"], jrows) if jrows else '<p class="box">실제 LLM 실행 기록이 생기면 두 결과물(특허 표와 답)을 직접 읽고 입력마다 어느 쪽이 나은지와 그 이유를 여기에 적는다. 규칙 모드 결과는 읽고 판단할 대상이 아니다.</p>'}</section>"""
    return body


def p06(ctx):
    inputs, stats, cmp, runs, judg, imgs, mock = ctx
    cap = {
        "demo_team_result.png": "팀 실행 결과: 최종 답, 운전 조건 범위, 특허 표(원문 대조 ✓/✗)",
        "demo_team_plan.png": "코디네이터가 나눈 과제 목록과 시간 막대",
        "demo_team_workers.png": "워커마다 받은 지시, 돌려준 결과, 점검 결과, 다시 맡긴 이유",
        "demo_team_redo.png": "점검이 워커의 실패(표를 돌려주지 않음)를 잡아 다시 맡긴 실제 사례 — 누출 감시 입력 1회차",
        "demo_single.png": "같은 입력의 단일 에이전트 결과",
        "demo_compare.png": "팀 vs 단일 비교 탭",
    }
    order = list(cap)
    imgs = sorted(imgs, key=lambda n: (order.index(n) if n in order else len(order), n))
    figs = "".join(f'<figure><img src="img/{E(n)}" alt="{E(cap.get(n, n))}"><figcaption>{E(cap.get(n, n))}</figcaption></figure>' for n in imgs) or "<p>화면 캡처가 아직 없다.</p>"
    body = f"""<section><h2>실행 방법</h2><ol>
<li>폴더에 <code>.env</code>를 만들고 <code>OPENAI_API_KEY=</code>를 넣는다(.env.example 참고). 키는 저장소와 화면 코드에 넣지 않는다.</li>
<li><code>실행_데모.bat</code> → http://127.0.0.1:8765 (FastAPI 서버가 에이전트 팀을 돌리고, 페이지는 서버를 부른다)</li>
<li>질문을 넣거나 위의 예시 버튼을 누르고 팀·단일·둘 다 가운데 골라 실행. 실행 중에는 시간 막대와 도구 호출 기록이 0.7초마다 채워진다.</li>
<li>저장된 실행을 골라 지난 결과를 다시 볼 수 있고, '팀 vs 단일 비교' 탭에서 compare.py 결과를 본다.</li></ol></section>
<section><h2>화면에서 보이는 것</h2><ul>
<li>최종 결과 옆에 코디네이터가 나눈 과제 목록(검색어, 후보 수, 나눈 기준, 과제별 지시와 특허)</li>
<li>워커마다 받은 지시와 돌려준 결과(행), 읽기 횟수·토큰·시간, 점검 결과(근거 불일치율·커버율)와 다시 맡긴 이유</li>
<li>워커가 언제 출발하고 돌아왔는지 시간 막대 — 동시에 일했는지, 누가 오래 걸렸는지, 다시 맡긴 시도가 언제였는지</li>
<li>결과가 이상할 때: 특허 표의 '워커' 칸이 그 행을 낸 과제(T2#1 등)를 가리키므로 어느 워커에서 생긴 문제인지 화면만 보고 찾을 수 있다</li></ul></section>
<section><h2>화면 캡처</h2>{figs}</section>"""
    return body


def p07(ctx):
    inputs, stats, cmp, runs, judg, imgs, mock = ctx
    mean = cmp.get("mean", {})
    bad = []
    for i in inputs:
        a = mean.get(i["id"])
        if not a:
            continue
        w = Counter(winner(k, a.get("team", {}).get(k), a.get("single", {}).get(k)) for k in ("relevant", "evidence_ok", "number_ok", "filled", "tokens", "seconds"))
        if w["single"] > w["team"]:
            bad.append(f"{i['label']} ({i['size']}): 단일 우세 {w['single']} / 팀 우세 {w['team']}")
    r = judg.get("retro", {})
    body = f"""<section><h2>공들인 부분</h2><ul>{''.join(f'<li>{E(x)}</li>' for x in r.get('effort', [
        '공보 PDF 1,000건을 LLM 없이 코드로 부분별로 나누고, 운전 조건 숫자가 든 문장을 미리 모아 워커가 읽는 양을 줄였다.',
        '근거 문장과 숫자를 원문 전문과 대조하는 점검을 코드로 만들어, LLM이 지어낸 근거를 잡아 그 과제만 다시 맡기게 했다.',
        '단일 에이전트에게 팀이 실제로 쓴 검색·읽기 횟수를 그대로 예산으로 주고, 두 구조를 같은 채점 코드로 세었다.',
        '데모 화면에서 행마다 그 행을 낸 워커가 보이게 해, 결과가 이상할 때 어느 워커 문제인지 화면만 보고 찾게 했다.'])) }</ul></section>
<section><h2>이 구조가 맞지 않았던 입력</h2><ul>{''.join(f'<li>{E(x)}</li>' for x in (r.get('misfit') or bad or ['실행 뒤 채워짐']))}</ul>
<p>특허 한두 건을 묻는 작은 입력은 나눌 일이 없어, 팀은 기획·종합 호출만큼 토큰과 시간이 더 든다(판별 질문 1이 '아니요'에 가까운 경우).</p></section>
<section><h2>고치고 싶은 부분</h2><ul>{''.join(f'<li>{E(x)}</li>' for x in r.get('improve', [
        '단위가 서로 다른 값(mA/㎠와 A/㎡ 등)을 코드로 환산해 운전 조건 범위를 한 단위로 모으기',
        '도면 그림은 지금 도면 설명 글만 읽는다. 필요한 몇 건만 이미지로 읽는 워커를 선택 과제로 붙이기',
        '작은 입력은 코디네이터가 바로 단일 경로로 보내는 라우팅(과제 1개면 기획 2번째 호출 생략)',
        '참조 집합을 키워드 대신 사람이 확인한 정답 목록으로 바꿔 회수율을 더 믿을 수 있게 하기'])) }</ul></section>
<section><h2>선택 과제</h2><p>{E(r.get('optional', '워커마다 다른 회사 모델: config.py의 COORDINATOR_MODEL·WORKER_MODEL·BASELINE_MODEL을 바꾸면 된다(현재 OpenAI만 시험). 같은 일을 두 워커에 맡겨 나은 쪽 고르기는 아직 하지 않았다.'))}</p></section>"""
    return body


# ── REPORT.md ────────────────────────────────────────────────────
def report_md(ctx):
    inputs, stats, cmp, runs, judg, imgs, mock = ctx
    mean = cmp.get("mean", {})
    lines = [f"# {TITLE}", "", f"> {SUBTITLE}", ""]
    if mock:
        lines += ["> ⚠️ 아래 수치는 규칙 모드(MOCK) 시험 결과입니다. LLM을 쓰지 않았으므로 실제 성능이 아닙니다. 올바른 API 키로 `실행_비교.bat`을 돌리면 다시 만들어집니다.", ""]
    lines += ["자세한 내용은 `과제제출/` 폴더의 HTML(과제결과00~07)에 있습니다.", "",
              "## 1. 만든 것", "",
              f"- 주제: 환경 엔지니어의 침출수 처리 특허 조사를 에이전트 팀에 맡긴다. 코디네이터는 처리 방식으로 나누고, 워커는 맡은 특허의 운전 조건·제거율 표 행을 만든다.",
              f"- 데이터: 국내 침출수 특허 {stats.get('patents')}건, {stats.get('pages')}쪽, 공백 뺀 {fmt(stats.get('chars_no_space'))}자 — 모델 하나의 컨텍스트에 들어가지 않는다.",
              f"- 만들어 둔 입력 {len(inputs)}개(`data/inputs.json`), 실제로 돌린 것: {run_plan(inputs, runs)}",
              "- 판별 질문: ① 나눌 일이 입력마다 달라진다(예) ② 워커끼리 결과를 보지 않는다(예) ③ 점검·종합이 필요하다(예) — 근거는 과제결과01", "",
              "## 2. 분업 구조", "",
              "| 정할 것 | 내용 |", "|---|---|",
              "| 나누는 기준 | 처리 방식(전해·고도산화, 막분리, 생물, 감시 제어 등) |",
              f"| 워커가 읽는 것 | 질문, 과제 지시, 맡은 특허(≤{C.MAX_PATENTS_PER_TASK}건), 다른 워커의 과제 이름 |",
              "| 워커가 돌려주는 것 | 특허별 행: 처리 방식, 공정, 운전 조건(항목·값·단위), 대상·결과, 원문 근거 문장 |",
              f"| 코드로 막는 것 | 과제 ≤{C.MAX_TASKS}, 워커 읽기 ≤{C.WORKER_READ_LIMIT}번(ToolCallLimitMiddleware), 다시 맡기기 ≤{C.MAX_REDO}번 |",
              "| 점검 기준 | 근거 문장·숫자를 원문과 코드로 대조, 커버율 |",
              "| 비교 대상 | 같은 도구·팀이 쓴 만큼의 호출 예산을 준 단일 에이전트 |", "",
              "## 3. 에이전트 구조", "", "```mermaid", MERMAID.replace("<br/>", " "), "```", "",
              "## 4. 비교 결과", "", "| 입력 | 크기 | 관련 행 (팀/단일) | 근거 실재율 (팀/단일) | 토큰 (팀/단일) | 초 (팀/단일) | 읽고 판단 |", "|---|---|---|---|---|---|---|"]
    for i in inputs:
        a = mean.get(i["id"])
        if not a:
            continue
        t, s = a.get("team", {}), a.get("single", {})
        jb = {"team": "팀", "single": "단일", "tie": "비슷"}.get(judg.get("inputs", {}).get(i["id"], {}).get("better"), "—")
        lines.append(f"| {i['label']} | {i['size']} | {t.get('relevant')} / {s.get('relevant')} | {t.get('evidence_ok')} / {s.get('evidence_ok')} | {t.get('tokens')} / {s.get('tokens')} | {t.get('seconds')} / {s.get('seconds')} | {jb} |")
    lines += ["", judg.get("overall", "결과물을 직접 읽은 판단은 실제 LLM 실행 뒤 적는다."), "",
              "## 5. 데모와 회고", ""]
    for n in imgs:
        lines.append(f"![{n}](과제제출/img/{n})")
    lines += ["", "- 공들인 부분, 맞지 않았던 입력, 고치고 싶은 부분: 과제결과07", ""]
    return "\n".join(lines)


# ── README.md: 과제제출 8쪽을 GitHub에서 그대로 읽히는 마크다운으로 ─────────
README_INTRO = """모두의강의 「에이전트 팀 꾸리기」 노드05 딥리서치 에이전트 만들기 [프로젝트] 과제입니다.
실습의 리서처 자리에 **특허 공보를 읽고 표를 채우는 워커**를 두고, 국내 침출수 특허 1,000건(11,392쪽, 공백 뺀 1,032만 자)에서
처리 방식별 운전 조건·제거율 매트릭스를 만드는 에이전트 팀을 LangGraph로 만들었습니다. 같은 조건의 단일 에이전트와도 비교합니다."""

README_TAIL = """## 폴더

| 파일 | 하는 일 |
|---|---|
| `build_corpus.py` | 공보 PDF 1,000건 → `data/corpus.jsonl` (청구항·효과·실시예·도면 설명·운전 조건 문장으로 나눔, LLM 안 씀) |
| `corpus.py` | BM25 검색, 부분 읽기, 근거 문장·숫자 원문 대조 |
| `agents.py` | 도구(`search_patents`, `read_patents`), 구조화 출력 형식, 프롬프트, 코디네이터·워커·단일 에이전트 |
| `checks.py` | 점검과 종합의 코드 계산: 대조, 다시 맡길지 판정, 운전 조건 범위, 요약 숫자 대조 |
| `graph.py` | 기획·워커·점검·종합 노드 (LangGraph `Send`로 워커 동시 실행) |
| `baseline.py` | 같은 도구·호출 예산의 단일 에이전트 |
| `compare.py` | 팀과 단일 에이전트를 입력마다 돌리고 지표 계산 → `output/compare.json`, `output/compare.md` |
| `make_report.py`, `html_to_md.py` | 실행 기록 → `과제제출/과제결과00~07_*.html`, `REPORT.md`, 이 `README.md` |
| `app.py`, `web/` | 데모 화면 (FastAPI + HTML) |
| `data/inputs.json` | 입력 24개(핵심 4 + 추가 데모 20)와 입력마다 사람이 나눠 본 분업 |
| `output/runs/` | 실제 실행 기록 (팀·단일 × 입력 × 회차) |
| `config.py` | 모델과 코드로 막는 상한 |
| `tests/` | 가짜 모델로 create_agent·ToolCallLimitMiddleware·구조화 출력 연결 시험 |

## 실행 (Windows)

1. 이 폴더에 `.env`를 만들고 `OPENAI_API_KEY=`를 넣습니다 (`.env.example` 참고). 키는 저장소에 올리지 않습니다.
2. `실행_비교.bat` — 처음 한 번 `.venv`를 만들고, 팀과 단일 에이전트를 돌려 `output/`에 기록한 뒤 `과제제출/` HTML, `REPORT.md`, 이 README를 다시 만듭니다. 끝난 실행은 건너뜁니다. 추가 데모 입력만 돌리려면 `실행_비교.bat --set demo`.
3. `실행_데모.bat` — http://127.0.0.1:8765 데모 화면. 저장된 실행을 불러오거나 새 질문을 넣어 실행합니다.

말뭉치(`data/corpus.jsonl`)와 공보 PDF는 저장소에 올리지 않았습니다. `침출수_데이터셋_1000건/`(metadata.jsonl + PDF/)를 이 폴더에 두고 `python build_corpus.py`를 돌리면 다시 만들어집니다.
LLM 없이 구조만 시험하려면 `MOCK_LLM=1`을 켜고 `python compare.py --runs 1` 또는 `python -m pytest -q tests`.
"""


def readme_md(bodies, mock, runs):
    from html_to_md import convert, gh_slug
    heads = {no: f"과제결과{no} · {title}" for no, title in PAGES}
    link_map = {fname(no, title): "#" + gh_slug(heads[no]) for no, title in PAGES}
    lines = [f"# {TITLE}", "", f"> {SUBTITLE}", "", README_INTRO, ""]
    if mock:
        lines += ["> ⚠️ 아래 수치는 규칙 모드(MOCK) 시험 결과입니다. LLM을 쓰지 않았으므로 실제 성능이 아닙니다.", ""]
    else:
        lines += [f"> 아래는 실제 LLM(OpenAI API) 실행 기록 {len(runs)}개로 만든 과제제출 결과 8쪽(과제결과00~07)을 쪽마다 그대로 옮긴 것입니다. "
                  "같은 내용의 HTML은 `과제제출/` 폴더에, 요약본은 [REPORT.md](REPORT.md)에 있습니다.", ""]
    lines += ["## 목차", ""]
    lines += [f"- [{heads[no]}]({link_map[fname(no, title)]})" for no, title in PAGES]
    lines += [f"- [폴더와 실행 방법](#{gh_slug('폴더')})", ""]
    for no, title in PAGES:
        lines += ["---", "", f"## {heads[no]}", "", convert(bodies[no], link_map, img_prefix="과제제출/", hshift=1).rstrip(), "",
                  f"<sub>원본 쪽: `과제제출/{fname(no, title)}` · [목차로](#목차)</sub>", ""]
    lines += ["---", "", README_TAIL]
    return "\n".join(lines)


def main():
    inputs, stats, cmp, runs, judg, imgs = load()
    mock = any(r.get("mock") for r in runs.values()) or not runs
    ctx = (inputs, stats, cmp, runs, judg, imgs, mock)
    SUB.mkdir(exist_ok=True)
    makers = {"00": p00, "01": p01, "02": p02, "03": p03, "04": p04, "05": p05, "06": p06, "07": p07}
    bodies = {}
    for no, title in PAGES:
        out = makers[no](ctx)
        body, head = out if isinstance(out, tuple) else (out, "")
        bodies[no] = body
        (SUB / fname(no, title)).write_text(page(no, title, body, mock, head), encoding="utf-8")
    (C.ROOT / "REPORT.md").write_text(report_md(ctx), encoding="utf-8")
    (C.ROOT / "README.md").write_text(readme_md(bodies, mock, runs), encoding="utf-8")
    print("과제제출:", ", ".join(fname(n, t) for n, t in PAGES), "| REPORT.md | README.md", "| MOCK" if mock else "| 실제 실행")


if __name__ == "__main__":
    main()
