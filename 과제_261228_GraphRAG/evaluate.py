"""확인 문항을 전후 에이전트에 넣고, 조회 상한을 바꿔 가며 결과가 얼마나 흔들리는지도 잰다.

판정(맞음 / 일부 맞음 / 틀림)은 이 스크립트가 하지 않는다. output/results.csv 를 사람이 읽고 적는다.
"""
import csv
from pathlib import Path
from agent import MAX_TRIPLES, make_agent
from build_graph import build

ROOT = Path(__file__).parent
if __name__ == "__main__":
    before, after, _ = build()
    A = {"바꾸기 전": make_agent(before), "바꾼 뒤": make_agent(after)}
    checks = list(csv.DictReader(open(ROOT / "data" / "checks.csv", encoding="utf-8-sig")))
    with open(ROOT / "output" / "results.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["번호", "질문", "기대 결과", "에이전트", "답", "조회한 삼중항 수", "잘림", "따라간 길"])
        for c in checks:
            for name, ag in A.items():
                r = ag.invoke({"question": c["질문"]})
                w.writerow([c["번호"], c["질문"], c["기대 결과"], name, r["answer"], len(r["triples"]), r["truncated"], r["path"]])
                print(c["번호"], name, r["answer"], len(r["triples"]), sep=" | ")
    print("\n조회 상한을 바꿔 본 결과 (문항 1~5의 답 첫머리)")
    with open(ROOT / "output" / "limit_sensitivity.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["상한", "에이전트", *[f"문항 {i}" for i in range(1, 6)]])
        for limit in (15, MAX_TRIPLES, 60, 120, 10**6):
            for name, g in (("바꾸기 전", before), ("바꾼 뒤", after)):
                ag = make_agent(g, limit)
                rs = [ag.invoke({"question": c["질문"]}) for c in checks[:5]]
                row = [r["answer"].split(":")[0].split(" ※")[0] + (" (잘림)" if r["truncated"] else "") for r in rs]
                w.writerow(["없음" if limit == 10**6 else limit, name, *row])
                print(limit, name, *row, sep=" | ")
