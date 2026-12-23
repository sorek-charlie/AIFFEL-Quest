"""항목별 케이스(data/demo_cases.csv, 20개씩 100건)를 실제 프로그램으로 돌려 '지난 기록'에 쌓는다.

  python run_cases.py            100건 모두 (4개씩 동시에)
  python run_cases.py 일정        한 항목만
결과: data/runs.db (화면의 '지난 기록'), reports/cases_last.csv (기대 항목과 비교)
평가셋(data/evalset.csv)과는 다른 문장이고, 채점·조정에는 쓰지 않는다.
"""
import csv
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

import agent
from core import config, store
from core.llm import LLMUnavailable, get_llm


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else None
    cases = [r for r in csv.DictReader((config.DATA / "demo_cases.csv").open(encoding="utf-8-sig"))
             if not only or r["item"] == only]
    try:
        get_llm()
    except LLMUnavailable as e:
        print(f"[멈춤] {e}")
        sys.exit(2)
    print(f"케이스 {len(cases)}건을 실행합니다 (4개씩 동시에). 2~4분쯤 걸립니다.")
    t0 = time.perf_counter()

    def one(c):
        try:
            s = agent.run(c["text"])
            store.save_run(s, origin="케이스", expected=c["item"])
            return c, s, None
        except Exception as e:  # 한 건이 실패해도 나머지는 계속
            return c, None, f"{type(e).__name__}: {e}"

    done = []
    with ThreadPoolExecutor(max_workers=4) as ex:
        for k, (c, s, err) in enumerate(ex.map(one, cases), 1):
            done.append((c, s, err))
            mark = "오류" if err else ("넘김" if s["handoff"] else "처리")
            got = s["category"] if s else "-"
            ok = "" if not s or got == c["item"] else f"  ← 기대 {c['item']}"
            print(f"  {k:3d}/{len(cases)} {c['id']} [{got} · {mark}] {c['text'][:30]}{ok}")

    tally = defaultdict(Counter)
    usd = 0.0
    with (config.REPORTS / "cases_last.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "기대 항목", "입력", "고른 범주", "확신도", "규칙/LLM", "넘김", "넘긴 이유", "결과 요약", "메모"])
        for c, s, err in done:
            if err:
                tally[c["item"]]["오류"] += 1
                w.writerow([c["id"], c["item"], c["text"], "", "", "", "", err, "", c["note"]])
                continue
            tally[c["item"]]["맞음" if s["category"] == c["item"] else "다름"] += 1
            tally[c["item"]]["넘김" if s["handoff"] else "처리"] += 1
            usd += sum((x.get("usd") or 0) for x in s.get("costs", []))
            w.writerow([c["id"], c["item"], c["text"], s["category"], s["confidence"], s["source"], int(s["handoff"]), s["reason"],
                        store.summary(s["category"], s["handoff"], s["reason"], s.get("result")), c["note"]])
    print("\n항목     기대와 같음  다름  처리  넘김  오류")
    for item in config.LABELS:
        t = tally.get(item)
        if t:
            print(f"{item:7s} {t['맞음']:8d} {t['다름']:5d} {t['처리']:5d} {t['넘김']:5d} {t['오류']:5d}")
    print(f"\n걸린 시간 {time.perf_counter() - t0:.0f}초 · 비용 약 ${usd:.3f}")
    print("화면을 새로 고치면(Ctrl+F5) '지난 기록'에 항목별로 보입니다. 비교표: reports/cases_last.csv")


if __name__ == "__main__":
    main()
