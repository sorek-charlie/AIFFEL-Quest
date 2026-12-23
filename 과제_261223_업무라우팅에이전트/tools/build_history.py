"""서로 다른 기록 100건(항목별 20건)을 만들어 data/history_seed.db에 저장한다.

  python tools/build_history.py          100건을 만든다 (OpenAI를 부름)
  python tools/build_history.py --reset  지난 기록(data/runs.db)을 백업하고 이 100건으로 바꾼다 (서버를 끄고 실행)
answer가 비어 있으면 실제 에이전트로 처리한 결과를, 있으면 사람이 쓴 안내 답을 저장한다.
사람에게 넘겨진 것이 하나라도 있으면 저장하지 않는다.
"""
import csv
import gc
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agent  # noqa: E402
from core import config, rules, store  # noqa: E402

RUNS = config.DB_PATH


def reset():
    if not config.SEED_PATH.exists():
        sys.exit("[멈춤] data/history_seed.db가 없습니다.")
    if RUNS.exists():
        bak = RUNS.with_name(f"runs_backup_{datetime.now():%Y%m%d_%H%M%S}.db")
        shutil.copy2(RUNS, bak)
        print("백업:", bak.name)
    shutil.copyfile(config.SEED_PATH, RUNS)
    print("지난 기록을 100건으로 바꿨습니다.")


def guide(text, category, answer):
    masked, _ = rules.mask(text)
    return {"masked": masked, "category": category, "confidence": 1.0, "source": "guide", "handoff": False, "reason": "",
            "result": {"kind": "guide", "answer": [a.strip() for a in answer.split("|")], "tool": "안내 답", "model": "사람이 작성"},
            "trace": [{"step": "안내 답", "note": "사람이 미리 써 둔 답", "ms": 1}], "checks": [], "costs": [], "total_ms": 1}


def main():
    rows = list(csv.DictReader((config.DATA / "history_seed.csv").open(encoding="utf-8-sig")))
    if len({rules.mask(r["text"])[0] for r in rows}) != len(rows):
        sys.exit("[멈춤] 같은 문장이 있습니다.")
    good = lambda r, s: not s["handoff"] and s["category"] == r["category"]

    def one(r):
        if r["answer"]:
            return guide(r["text"], r["category"], r["answer"])
        s = agent.run(r["text"], {"memory": False})
        return s if good(r, s) else agent.run(r["text"], {"memory": False})  # 한 번만 다시

    with ThreadPoolExecutor(max_workers=6) as ex:
        states = list(ex.map(one, rows))
    done, bad = [], 0
    for r, s in zip(rows, states):
        ok = good(r, s)
        bad += not ok
        print("OK " if ok else "NG ", r["category"], "|", s["masked"], "|", store.summary(s["category"], s["handoff"], s["reason"], s["result"]))
        done.append((r, s))
    if bad:
        sys.exit(f"[멈춤] {bad}건이 처리되지 않아 저장하지 않았습니다.")
    tmp = config.DATA / "history_seed.tmp.db"
    tmp.unlink(missing_ok=True)
    store.DB_PATH, store._migrated = tmp, False
    for r, s in done:
        store.save_run(s, origin="기록 100", expected=r["category"])
    gc.collect()
    shutil.copyfile(tmp, config.SEED_PATH)
    tmp.unlink()
    print(f"{len(done)}건 저장: data/history_seed.db")


if __name__ == "__main__":
    reset() if "--reset" in sys.argv else main()
