"""실행 결과 만들기: 요청 여러 건을 에이전트에 넣고, 멈춘 건에는 담당자 답(data/demo_script.csv)을 넣어 끝까지 보낸다.

  python run_demo.py start    # 요청을 넣는다 → 자동 처리되거나 승인 대기에서 멈춘다 (프로그램 종료)
  python run_demo.py answer   # 프로그램을 다시 켜서, 체크포인터 파일에 남은 대기 건에 답을 넣는다
  python run_demo.py report   # output/run_log.json 정리

start와 answer를 다른 프로세스로 돌리므로, 대기 건이 체크포인터 파일에 남아 있다가 이어지는지도 함께 확인된다.
"""
import csv
import json
import sys
import time

from agent import ACTIONS, Agent
from catalog import parse_subjects
from config import DATA, GATE_PRESET, MOCK, OUTPUT, PLAN_MODEL

LOG = OUTPUT / ("run_log_mock.json" if MOCK else "run_log.json")


def script():
    with open(DATA / "evalset.csv", encoding="utf-8") as f:
        ev = {r["id"]: r for r in csv.DictReader(f)}
    with open(DATA / "demo_script.csv", encoding="utf-8") as f:
        return [(r, ev[r["id"]]) for r in csv.DictReader(f)]


def load():
    return json.loads(LOG.read_text(encoding="utf-8")) if LOG.exists() else {"cases": {}}


def save(log):
    LOG.write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")


def start():
    a, log = Agent(), {"cases": {}, "mode": "MOCK" if MOCK else PLAN_MODEL, "preset": GATE_PRESET,
                       "started": time.strftime("%Y-%m-%d %H:%M:%S")}
    for s, r in script():
        req = {"purpose_text": r["purpose_text"], "memo": r["memo"], "requester": r["requester"],
               "subjects": parse_subjects(r["subjects"])}
        tid = a.start(req, thread_id=f"DEMO-{r['id']}-{time.strftime('%H%M%S')}")
        v = a.snapshot(tid)
        log["cases"][r["id"]] = {"thread_id": tid, "purpose_text": r["purpose_text"], "label": r["needs_review"],
                                 "stopped": v["waiting"], "reasons": v.get("stop_reasons") or [],
                                 "plan_docs": [d["code"] for d in v["plan"]["docs"]], "answers": []}
        print(r["id"], "멈춤 " + " ".join(v["stop_reasons"]) if v["waiting"] else "자동 처리", flush=True)
    a.close()
    save(log)


def answer():
    a, log = Agent(), load()        # 새 프로세스에서 체크포인터 파일을 다시 연다
    for s, r in script():
        c = log["cases"].get(r["id"])
        if not c or not c["stopped"]:
            continue
        steps = [x for x in s["answers"].split(" > ") if x]
        for step in steps:
            if not a.snapshot(c["thread_id"])["waiting"]:
                break
            act, _, text = step.partition(":")
            ans = {"action": act}
            if act == "reject":
                ans["note"] = text
            elif act == "rejudge":
                ans["instruction"] = text
            elif act == "edit":
                ans["remove"] = [x for x in text.split(",") if x]
                ans["note"] = "뺌 " + text
            a.resume(c["thread_id"], ans)
            v = a.snapshot(c["thread_id"])
            c["answers"].append({"action": ACTIONS[act], "text": text,
                                 "after": "승인 대기" if v["waiting"] else v["status"],
                                 "plan_docs": [d["code"] for d in v["plan"]["docs"]],
                                 "reasons": v.get("stop_reasons") or []})
            print(r["id"], ACTIONS[act], "→", c["answers"][-1]["after"], flush=True)
    for c in log["cases"].values():
        v = a.snapshot(c["thread_id"])
        c.update(final=v["status"] if not v["waiting"] else "승인 대기", llm_calls=v["llm_calls"],
                 receipt=v.get("receipt"), final_docs=[d["code"] for d in (v.get("final_docs") or [])])
    log["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
    save(log)
    a.close()


if __name__ == "__main__":
    {"start": start, "answer": answer}[sys.argv[1] if len(sys.argv) > 1 else "start"]()
