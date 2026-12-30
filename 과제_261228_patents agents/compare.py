"""팀과 단일 에이전트를 같은 입력으로 돌리고 지표를 계산한다.

  python compare.py --runs 2            # data/inputs.json 의 입력 모두, 입력마다 2번
  python compare.py --only one_patent   # 입력 하나만
  python compare.py --report            # 이미 저장된 실행 기록으로 표만 다시 만든다

단일 에이전트에는 같은 모델 계열(팀의 큰 모델), 같은 도구, 같은 입력 실행에서 팀이 실제로 쓴 만큼의
검색·읽기 호출 예산을 준다. 실행 기록은 output/runs/, 지표는 output/compare.json·compare.md 에 남는다.
"""
import argparse
import json
import re
import statistics
import sys
import time

import config as C
from baseline import run_baseline
from corpus import get_corpus
from graph import run_team

INPUTS = json.loads((C.DATA / "inputs.json").read_text(encoding="utf-8"))

METRICS = [
    ("relevant", "관련 특허 행 수", "질문에 맞는 특허를 몇 건 표에 담았나 (많을수록 폭이 넓다)"),
    ("ref_found", "참조 집합에서 찾은 수", "청구항·요약 키워드로 코드가 미리 만든 참조 집합 가운데 표에 들어간 수"),
    ("ref_precision", "참조 집합 적중률", "표에 넣은 관련 특허 가운데 참조 집합에 드는 비율 (엉뚱한 특허를 덜 넣었나)"),
    ("evidence_ok", "근거 문장 실재율", "evidence 문장이 공보 원문에 그대로 있는 행의 비율 (지어낸 근거가 없나)"),
    ("number_ok", "숫자 실재율", "운전 조건 값의 숫자가 원문에 있는 비율 (숫자를 지어내지 않았나)"),
    ("filled", "조건 칸 채움률", "관련 행 가운데 원문으로 확인된 조건이 하나 이상 있는 비율"),
    ("summary_num_ok", "요약 숫자 대조율", "최종 답에 쓴 숫자가 표·범위에 있는 비율"),
    ("tokens", "토큰(입력+출력)", "비용과 직결"),
    ("cost", "추정 비용($)", "config.PRICE 기준 추정"),
    ("seconds", "걸린 시간(초)", "워커가 동시에 일한 효과"),
    ("tool_calls", "도구 호출 수", "검색 + 읽기"),
]


def reference(inp: dict) -> set:
    cp = get_corpus()
    if inp.get("reference_ids"):
        return set(inp["reference_ids"])
    pat = re.compile(inp["reference"])
    return {d["id"] for d in cp.docs if pat.search(d["title"] + d["abstract"] + d["claims"][:3000])}


def evaluate(rec: dict, inp: dict) -> dict:
    fin = rec.get("final", {})
    rows = [r for r in fin.get("matrix", []) if r.get("relevant")]
    ref = reference(inp)
    n = len(rows)
    nums = [c for r in rows for c in r["conditions"] if c.get("ok") is not None]
    found = {r["patent_id"] for r in rows} & ref
    return {
        "relevant": n,
        "ref_found": len(found),
        "ref_total": len(ref),
        "ref_precision": round(len(found) / n, 3) if n else 0.0,
        "evidence_ok": round(sum(1 for r in rows if r["quote_ok"]) / n, 3) if n else 0.0,
        "number_ok": round(sum(1 for c in nums if c["ok"]) / len(nums), 3) if nums else None,
        "filled": round(sum(1 for r in rows if any(c.get("ok") for c in r["conditions"])) / n, 3) if n else 0.0,
        "summary_num_ok": fin.get("summary_check", {}).get("ok_ratio"),
        "tokens": rec["tokens"]["in"] + rec["tokens"]["out"],
        "tokens_in": rec["tokens"]["in"], "tokens_out": rec["tokens"]["out"],
        "cost": rec["cost"],
        "seconds": rec["seconds"],
        "tool_calls": rec["tool_calls"]["search"] + rec["tool_calls"]["read"],
        "search_calls": rec["tool_calls"]["search"], "read_calls": rec["tool_calls"]["read"],
        "redo": sum(1 for v in rec.get("reviews", []) if v.get("redo")) if rec["system"] == "team" else None,
        "error": rec.get("single", {}).get("error") if rec["system"] == "single" else
        ([w["error"] for w in rec.get("workers", []) if w.get("error")] or None),
    }


def say(*parts):
    """화면과 output/run_log.txt 에 함께 남긴다(창을 닫아도 진행 상황을 볼 수 있게)."""
    msg = " ".join(str(x) for x in parts)
    print(msg, flush=True)
    C.OUTPUT.mkdir(exist_ok=True)
    with open(C.OUTPUT / "run_log.txt", "a", encoding="utf-8") as f:
        f.write(time.strftime("%H:%M:%S ") + msg + "\n")


def save(rec: dict, name: str):
    C.RUNS.mkdir(parents=True, exist_ok=True)
    (C.RUNS / f"{name}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1, default=list), encoding="utf-8")


def mean(xs):
    xs = [x for x in xs if isinstance(x, (int, float))]
    return round(statistics.mean(xs), 3) if xs else None


def report():
    """output/runs/ 의 기록을 모아 compare.json, compare.md 를 만든다."""
    by = {i["id"]: i for i in INPUTS}
    rows = []
    for f in sorted(C.RUNS.glob("*.json")):
        if f.name.startswith("live_"):
            continue
        rec = json.loads(f.read_text(encoding="utf-8"))
        m = re.match(r"(.+)_(team|single)_(\d+)$", f.stem)
        if not m or m.group(1) not in by:
            continue
        rows.append({"input": m.group(1), "system": m.group(2), "run": int(m.group(3)), "file": f.name, **evaluate(rec, by[m.group(1)])})
    agg = {}
    for inp in INPUTS:
        for sysname in ("team", "single"):
            rs = [r for r in rows if r["input"] == inp["id"] and r["system"] == sysname]
            if rs:
                agg.setdefault(inp["id"], {})[sysname] = {k: mean([r[k] for r in rs]) for k, *_ in METRICS} | {"runs": len(rs)}
    out = {"metrics": [{"key": k, "label": l, "why": w} for k, l, w in METRICS], "runs": rows, "mean": agg,
           "models": {"coordinator": C.BIG_MODEL, "worker": C.SMALL_MODEL, "single": C.BASELINE_MODEL},
           "limits": {"MAX_TASKS": C.MAX_TASKS, "MAX_PATENTS_PER_TASK": C.MAX_PATENTS_PER_TASK, "WORKER_READ_LIMIT": C.WORKER_READ_LIMIT,
                      "READ_BATCH": C.READ_BATCH, "MAX_REDO": C.MAX_REDO, "CANDIDATES": C.CANDIDATES},
           "made": time.strftime("%Y-%m-%d %H:%M")}
    C.OUTPUT.mkdir(exist_ok=True)
    (C.OUTPUT / "compare.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    md = [f"# 팀 vs 단일 에이전트 비교 ({out['made']})", "",
          f"모델: 코디네이터 {C.BIG_MODEL}, 워커 {C.SMALL_MODEL}, 단일 에이전트 {C.BASELINE_MODEL}. 값은 입력별 실행 평균.", ""]
    for inp in INPUTS:
        a = agg.get(inp["id"])
        if not a:
            continue
        md += [f"## {inp['label']} ({inp['id']}, 입력 크기 {inp['size']})", "", f"> {inp['question']}", "",
               "| 지표 | 팀 | 단일 | 왜 보나 |", "|---|---|---|---|"]
        for k, l, w in METRICS:
            t, s = a.get("team", {}).get(k), a.get("single", {}).get(k)
            md.append(f"| {l} | {'—' if t is None else t} | {'—' if s is None else s} | {w} |")
        md.append("")
    md += ["## 실행별 기록", "", "| 입력 | 구조 | 회 | 관련 행 | 근거 실재 | 숫자 실재 | 토큰 | 초 | 도구 | 다시 맡김 | 오류 |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        md.append(f"| {r['input']} | {r['system']} | {r['run']} | {r['relevant']} | {r['evidence_ok']} | {r['number_ok']} | {r['tokens']} | {r['seconds']} | {r['tool_calls']} | {r['redo'] if r['redo'] is not None else '—'} | {'있음' if r['error'] else ''} |")
    (C.OUTPUT / "compare.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=2, help="핵심 입력(set=core)마다 실행 횟수")
    ap.add_argument("--demo-runs", type=int, default=1, help="추가 데모 입력(set=demo)마다 실행 횟수")
    ap.add_argument("--set", default="all", choices=["all", "core", "demo"])
    ap.add_argument("--only", default="")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--redo", action="store_true", help="이미 있는 실행 기록도 다시 돌린다")
    ap.add_argument("--start", type=int, default=1, help="실행 번호 시작 (이어서 돌릴 때)")
    a = ap.parse_args()
    if not a.report and not C.MOCK and C.RUNS.exists():
        # 규칙 모드(MOCK) 기록은 실제 실행과 섞이지 않게 옆으로 옮긴다
        moved = 0
        for f in C.RUNS.glob("*.json"):
            try:
                if json.loads(f.read_text(encoding="utf-8")).get("mock"):
                    (C.OUTPUT / "mock_runs").mkdir(exist_ok=True)
                    f.replace(C.OUTPUT / "mock_runs" / f.name); moved += 1
            except Exception:
                pass
        if moved:
            print(f"규칙 모드 기록 {moved}개를 output/mock_runs 로 옮겼습니다.", flush=True)
    if not a.report:
        print(f"모델: 코디네이터 {C.BIG_MODEL}, 워커 {C.SMALL_MODEL}, 단일 {C.BASELINE_MODEL} · API 키 출처: {C.KEY_SOURCE}", flush=True)
        todo = [i for i in INPUTS if (not a.only or i["id"] in a.only.split(",")) and (a.set == "all" or i.get("set", "core") == a.set)]
        # 핵심 입력 먼저, 그 안에서는 싼 입력부터: 처음 몇 분 안에 API 연결 문제를 알 수 있다
        todo.sort(key=lambda i: (i.get("set", "core") != "core", {"작음": 0, "중간": 1, "큼": 2}.get(i["size"], 3)))
        for inp in todo:
            n = a.runs if inp.get("set", "core") == "core" else a.demo_runs
            for r in range(a.start, a.start + n):
                done = [C.RUNS / f"{inp['id']}_{x}_{r}.json" for x in ("team", "single")]
                if not a.redo and all(f.exists() and json.loads(f.read_text(encoding="utf-8")).get("mock") == C.MOCK for f in done):
                    print(f"=== {inp['id']} #{r} 이미 있음, 건너뜀 (--redo 로 다시)", flush=True)
                    continue
                say(f"=== {inp['id']} #{r} 팀 ===")
                try:
                    team = run_team(inp["question"], run_id=f"{inp['id']}-team-{r}")
                except Exception as e:
                    msg = C.safe_error(e)
                    if "Authentication" in msg or "401" in msg:
                        say("API 키가 거절되었습니다(401). 이 폴더의 .env 에 올바른 OPENAI_API_KEY 를 넣고 다시 실행하세요.")
                        return 1
                    say("팀 실행 오류, 다음으로 넘어갑니다:", msg)
                    continue
                save(team, f"{inp['id']}_team_{r}")
                e = evaluate(team, inp)
                say(json.dumps({k: e[k] for k in ("relevant", "evidence_ok", "number_ok", "tokens", "seconds", "tool_calls", "redo")}, ensure_ascii=False))
                say(f"=== {inp['id']} #{r} 단일 (검색 {team['tool_calls']['search']}번, 읽기 {team['tool_calls']['read']}번) ===")
                try:
                    single = run_baseline(inp["question"], team["tool_calls"]["search"], team["tool_calls"]["read"], run_id=f"{inp['id']}-single-{r}")
                except Exception as e:
                    say("단일 실행 오류, 다음으로 넘어갑니다:", C.safe_error(e))
                    continue
                save(single, f"{inp['id']}_single_{r}")
                e = evaluate(single, inp)
                say(json.dumps({k: e[k] for k in ("relevant", "evidence_ok", "number_ok", "tokens", "seconds", "tool_calls")}, ensure_ascii=False))
    out = report()
    print("\n비교표:", C.OUTPUT / "compare.md")
    try:
        import make_report
        make_report.main()
    except Exception as e:  # 보고서 쪽 오류가 실행 기록을 망치지 않게
        print("과제제출 HTML 만들기 실패:", C.safe_error(e))
    return 0


if __name__ == "__main__":
    sys.exit(main())
