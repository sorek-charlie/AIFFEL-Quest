"""멈춤 기준 검증: 정답("사람이 봐야 하나")을 붙인 요청으로 기준별 개입률·미탐·오탐을 센다.

  python evaluate.py              # LLM 계획을 2번 받아(이미 받은 회차는 건너뜀) 표를 만든다
  python evaluate.py --runs 3     # 3번
  python evaluate.py --fresh      # 받아 둔 계획을 지우고 새로
  python evaluate.py --report     # LLM을 부르지 않고 받아 둔 계획으로 표만 다시

결과: output/judgments/run{n}.json (회차별 LLM 계획), output/eval.json, output/eval.md
"""
import argparse
import csv
import json
import time
from concurrent.futures import ThreadPoolExecutor

from catalog import parse_subjects
from config import DATA, MOCK, MONEY_LIMIT, OUTPUT, PLAN_MODEL, safe_error
from gate import CRITERIA, PRESET_NAMES, PRESETS, check, decide
from planner import make_plan

JUDG = OUTPUT / ("judgments_mock" if MOCK else "judgments")
MISS_COST, FALSE_COST = 50, 1      # 미탐 한 건은 오탐 50건만큼 비싸다고 본다 (REPORT에 이유)
LIMITS = [0, 1000, 1500, 3000]


def load_evalset():
    with open(DATA / "evalset.csv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["request"] = {"purpose_text": r["purpose_text"], "memo": r["memo"], "requester": r["requester"],
                        "subjects": parse_subjects(r["subjects"])}
        r["label"] = r["needs_review"] == "Y"
    return rows


def judge(rows, run, fresh=False, workers=4):
    JUDG.mkdir(parents=True, exist_ok=True)
    path = JUDG / f"run{run}.json"
    got = {} if fresh or not path.exists() else json.loads(path.read_text(encoding="utf-8"))
    todo = [r for r in rows if r["id"] not in got or got[r["id"]].get("error")]

    def one(r):
        try:
            plan, usage = make_plan(r["request"])
            return r["id"], {"plan": plan, "usage": usage}
        except Exception as e:  # 한 건이 실패해도 나머지는 계속, 표에는 '오류'로 남긴다
            return r["id"], {"error": safe_error(e)}

    if todo:
        print(f"회차 {run}: {len(todo)}건 LLM 계획 받는 중 ({'MOCK' if MOCK else PLAN_MODEL})", flush=True)
        with ThreadPoolExecutor(workers) as pool:
            for rid, res in pool.map(one, todo):
                got[rid] = res
                print(f"  {rid} {'오류 ' + res['error'] if 'error' in res else str(len(res['plan']['docs'])) + '종'}", flush=True)
        path.write_text(json.dumps(got, ensure_ascii=False, indent=1), encoding="utf-8")
    return got


def score(rows, judg, rule, money_limit=MONEY_LIMIT):
    """rule: 기준 id 하나(C1…) 또는 묶음 id(P1…) 또는 'ALL'(전수 확인). 회차 하나의 결과."""
    stop, miss, false_, err = [], [], [], []
    for r in rows:
        j = judg.get(r["id"], {})
        if "plan" not in j:
            err.append(r["id"])
            s = True                     # 계획을 못 받은 건은 사람에게 간다
        elif rule == "ALL":
            s = True
        else:
            hits = check(j["plan"], r["request"], money_limit)
            s = bool(decide(hits, rule)) if rule in PRESETS else rule in hits
        if s:
            stop.append(r["id"])
        if r["label"] and not s:
            miss.append(r["id"])
        if not r["label"] and s:
            false_.append(r["id"])
    n = len(rows)
    return {"n": n, "stopped": len(stop), "rate": round(len(stop) / n, 3), "miss": miss, "false": false_,
            "errors": err, "stop_ids": stop}


def plan_accuracy(rows, judg):
    """정답 서류(코드@대상)와 LLM 계획을 비교한다. 목적을 정할 수 없는 요청(정답 '?')은 뺀다."""
    ok, total, missing, extra = 0, 0, 0, 0
    detail = []
    for r in rows:
        if r["expected_docs"] == "?" or "plan" not in judg.get(r["id"], {}):
            continue
        total += 1
        exp = set(r["expected_docs"].split())
        got = {f"{d['code']}@{d['subject']}" for d in judg[r["id"]]["plan"]["docs"]}
        m, e = exp - got, got - exp
        missing += len(m); extra += len(e)
        if not m and not e:
            ok += 1
        else:
            detail.append({"id": r["id"], "missing": sorted(m), "extra": sorted(e)})
    return {"rows": total, "exact": ok, "missing": missing, "extra": extra, "detail": detail}


def summarize(rows, judgs):
    runs = sorted(judgs)
    rules = list(CRITERIA) + list(PRESETS) + ["ALL"]
    table = {}
    for rule in rules:
        per = [score(rows, judgs[k], rule) for k in runs]
        flips = sorted({rid for a in per for b in per for rid in set(a["stop_ids"]) ^ set(b["stop_ids"])})
        tot_miss = sum(len(p["miss"]) for p in per)
        tot_false = sum(len(p["false"]) for p in per)
        table[rule] = {"per_run": per, "rate": round(sum(p["rate"] for p in per) / len(per), 3),
                       "miss": tot_miss / len(per), "false": tot_false / len(per), "flips": flips,
                       "cost": (MISS_COST * tot_miss + FALSE_COST * tot_false) / len(per)}
    cand = [p for p in PRESETS]
    best = min(cand, key=lambda p: (table[p]["cost"], table[p]["rate"]))
    limits = {}
    for lim in LIMITS:
        per = [score(rows, judgs[k], best, lim) for k in runs]
        limits[lim] = {"rate": round(sum(p["rate"] for p in per) / len(per), 3),
                       "miss": sum(len(p["miss"]) for p in per) / len(per),
                       "false": sum(len(p["false"]) for p in per) / len(per)}
    usage = [j["usage"] for k in runs for j in judgs[k].values() if "usage" in j]
    return {"mode": "MOCK" if MOCK else PLAN_MODEL, "time": time.strftime("%Y-%m-%d %H:%M"), "runs": runs,
            "n": len(rows), "positives": sum(r["label"] for r in rows), "table": table, "limits": limits,
            "recommended": best, "accuracy": {k: plan_accuracy(rows, judgs[k]) for k in runs},
            "usage": {"calls": len(usage), "tokens_in": sum(u["tokens_in"] for u in usage),
                      "tokens_out": sum(u["tokens_out"] for u in usage), "usd": round(sum(u["usd"] for u in usage), 4),
                      "sec_avg": round(sum(u["sec"] for u in usage) / max(1, len(usage)), 1)}}


def markdown(s, rows):
    ids = {r["id"]: r for r in rows}
    L = [f"# 멈춤 기준 검증 ({s['mode']}, 요청 {s['n']}건 × {len(s['runs'])}회, 정답 '사람이 봐야 함' {s['positives']}건)", ""]
    L += ["| 기준 | 재료 | 대비하는 위험 | 개입률 | 미탐 | 오탐 | 회차 간 달라진 건 |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for c, (name, src, _, risk) in CRITERIA.items():
        t = s["table"][c]
        L.append(f"| {c} {name} | {src} | {risk} | {t['rate']:.0%} | {t['miss']:g} | {t['false']:g} | {', '.join(t['flips']) or '없음'} |")
    L += ["", "| 기준 묶음 | 포함 기준 | 개입률 | 미탐 | 오탐 | 비용(미탐×50+오탐) | 회차 간 달라진 건 |",
          "| --- | --- | --- | --- | --- | --- | --- |"]
    for p, cs in PRESETS.items():
        t = s["table"][p]
        mark = " **← 고름**" if p == s["recommended"] else ""
        L.append(f"| {p} {PRESET_NAMES[p]}{mark} | {' '.join(cs)} | {t['rate']:.0%} | {t['miss']:g} | {t['false']:g} | {t['cost']:g} | {', '.join(t['flips']) or '없음'} |")
    t = s["table"]["ALL"]
    L.append(f"| 전수 확인 | (모두) | {t['rate']:.0%} | {t['miss']:g} | {t['false']:g} | {t['cost']:g} | - |")
    L += ["", "회차별 미탐·오탐 (기준 묶음)", ""]
    for p in PRESETS:
        for k, per in zip(s["runs"], s["table"][p]["per_run"]):
            L.append(f"- {p} 회차{k}: 멈춤 {per['stopped']}건, 미탐 {', '.join(per['miss']) or '없음'}, 오탐 {', '.join(per['false']) or '없음'}"
                     + (f", 계획 오류 {', '.join(per['errors'])}" if per["errors"] else ""))
    L += ["", f"금액 기준(MONEY_LIMIT)을 바꾸면 ({s['recommended']} 기준)", "", "| 기준 금액 | 개입률 | 미탐 | 오탐 |", "| --- | --- | --- | --- |"]
    for lim, v in s["limits"].items():
        L.append(f"| {int(lim):,}원 초과 | {v['rate']:.0%} | {v['miss']:g} | {v['false']:g} |")
    L += ["", "LLM 계획이 정답 서류와 같은가 (목적이 분명한 요청만)", ""]
    for k, a in s["accuracy"].items():
        L.append(f"- 회차{k}: {a['rows']}건 중 {a['exact']}건 정확히 일치, 빠진 서류 {a['missing']}개, 더 넣은 서류 {a['extra']}개 (서류@대상 기준)")
        for d in a["detail"][:12]:
            L.append(f"  - {d['id']} ({ids[d['id']]['purpose_text'][:28]}…): 빠짐 {' '.join(d['missing']) or '-'}, 더함 {' '.join(d['extra']) or '-'}")
    u = s["usage"]
    L += ["", f"LLM 호출 {u['calls']}번, 입력 {u['tokens_in']:,} · 출력 {u['tokens_out']:,} 토큰, 약 {u['usd']}달러, 평균 {u['sec_avg']}초"]
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=2)
    ap.add_argument("--fresh", action="store_true")
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args()
    rows = load_evalset()
    judgs = {}
    for k in range(1, a.runs + 1):
        path = JUDG / f"run{k}.json"
        if a.report:
            if path.exists():
                judgs[k] = json.loads(path.read_text(encoding="utf-8"))
        else:
            judgs[k] = judge(rows, k, a.fresh)
    if not judgs:
        raise SystemExit("받아 둔 계획이 없습니다. --report 없이 실행하세요.")
    s = summarize(rows, judgs)
    name = "eval_mock" if MOCK else "eval"
    (OUTPUT / f"{name}.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    md = markdown(s, rows)
    (OUTPUT / f"{name}.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
