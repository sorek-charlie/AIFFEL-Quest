"""평가셋을 조정용(tune)과 holdout으로 나눈다. 라우터를 만들기 전에 한 번만 실행한다.

- 정답 범주별로 비율이 비슷하도록 층화해서 나눈다(holdout 30%).
- 범주별 몫의 소수점은 '큰 나머지' 순으로 배분하고, 같은 범주 안에서는 시드 42로 섞는다.
- 결과는 data/evalset.csv의 split 열에 남는다. 다시 실행해도 같은 결과가 나온다.
"""
import csv, random
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC, DST = ROOT / "data/evalset_source.csv", ROOT / "data/evalset.csv"
SEED, RATIO = 42, 0.3

rows = list(csv.DictReader(SRC.open(encoding="utf-8-sig")))
groups = defaultdict(list)
for r in rows:
    groups[r["label"]].append(r)
total_hold = round(len(rows) * RATIO)
quota = {k: len(v) * RATIO for k, v in groups.items()}
base = {k: int(q) for k, q in quota.items()}
rng = random.Random(SEED)
order = sorted(groups, key=lambda k: (-(quota[k] - base[k]), rng.random()))
for k in order[: total_hold - sum(base.values())]:
    base[k] += 1
for k, items in groups.items():
    ids = sorted(r["id"] for r in items)
    rng.shuffle(ids)
    hold = set(ids[: base[k]])
    for r in items:
        r["split"] = "holdout" if r["id"] in hold else "tune"
fields = list(rows[0].keys())
with DST.open("w", encoding="utf-8-sig", newline="") as f:
    w = csv.DictWriter(f, fieldnames=fields)
    w.writeheader()
    w.writerows(rows)
for k in groups:
    n = len(groups[k]); h = base[k]
    print(f"{k:6s} 전체 {n}  조정용 {n-h}  holdout {h}")
print(f"합계 {len(rows)}  조정용 {len(rows)-total_hold}  holdout {total_hold}")
