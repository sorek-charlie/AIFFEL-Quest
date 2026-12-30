"""같은 조건의 단일 에이전트: 같은 도구(search_patents, read_patents), 팀이 실제로 쓴 만큼의 호출 예산.

  python baseline.py "질문" --search 3 --read 14
"""
import argparse
import json
import time
import uuid

import config as C
from agents import PROGRESS, log, run_single
from checks import build_matrix, param_ranges, summary_numbers


def run_baseline(question: str, search_budget: int, read_budget: int, run_id: str | None = None) -> dict:
    run_id = run_id or uuid.uuid4().hex[:10]
    t0 = time.time()
    log(run_id, kind="run", who="single", question=question)
    res = run_single(question, max(1, search_budget), max(1, read_budget), run_id)
    matrix = build_matrix([(r, "single") for r in res["rows"]])
    ranges = param_ranges(matrix)
    rec = {
        "run_id": run_id, "system": "single", "question": question, "started": t0, "seconds": round(time.time() - t0, 1),
        "models": {"single": C.BASELINE_MODEL}, "mock": C.MOCK,
        "budget": {"search": search_budget, "read": read_budget},
        "single": {k: v for k, v in res.items() if k not in ("rows",)} | {"start": round(res["start"] - t0, 2), "end": round(res["end"] - t0, 2)},
        "final": {"summary": res["summary"], "summary_check": summary_numbers(res["summary"], matrix, ranges),
                  "matrix": matrix, "ranges": ranges},
        "tool_calls": {"search": res["search_calls"], "read": res["read_calls"]},
        "tokens": {"in": res["usage"]["in"], "out": res["usage"]["out"]},
        "cost": res["cost"],
        "events": list(PROGRESS.get(run_id, [])),
    }
    return rec


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("question")
    ap.add_argument("--search", type=int, default=3)
    ap.add_argument("--read", type=int, default=12)
    a = ap.parse_args()
    r = run_baseline(a.question, a.search, a.read)
    print(json.dumps({k: r[k] for k in ("seconds", "tool_calls", "tokens", "cost")}, ensure_ascii=False))
    print(r["final"]["summary"][:2000])
