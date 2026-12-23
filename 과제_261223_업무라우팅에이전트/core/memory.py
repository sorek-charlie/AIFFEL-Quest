"""비슷한 기록 찾기 (data/history_seed.db, 서로 다른 30건).

새 메시지가 저장된 기록과 '같은 것을 묻는' 문장이면 그 기록을 쓴다.
- 지원사업 · 설비 기술 · 범위 밖: 저장된 답을 그대로 돌려준다. 근거 줄이 지금 문서에도 있을 때만 쓴다.
- 일정 · 지출: 범주만 가져오고, 날짜 · 금액은 새 메시지로 다시 처리한다(저장된 값을 베끼지 않음).
글자가 비슷한 것만으로는 고르지 않는다. '수질개선 사업 마감'과 '스마트공장 사업 마감'은 글자는 비슷해도 답이 다르다.
그래서 글자가 똑같지 않으면 LLM에게 여러 번 물어, 같은 기록을 고른 비율을 확신도로 쓴다.
"""
import json
import re
import sqlite3
from collections import Counter
from contextlib import closing

from . import config, docs
from .llm import cost_usd

# 사업 · 설비 이름. 이름이 다르면 답도 다르므로 LLM에게 묻기 전에 코드로 뺀다.
TARGETS = {
    "스마트공장": r"스마트\s*공장", "수출 바우처": r"바우처", "중진공": r"중진공|중소벤처기업진흥공단", "수질개선": r"수질\s*개선",
    "RO": r"(?<![A-Za-z])RO(?![A-Za-z])|역삼투", "UV": r"(?<![A-Za-z])UV(?![A-Za-z])|자외선", "전기분해": r"전기\s*분해|전극", "펌프·유량": r"펌프|유량",
}

_cache = {"mtime": None, "rows": []}


def records():
    """저장된 기록 [{id, masked, category, result}]. 파일이 바뀌면 다시 읽는다."""
    if not config.SEED_PATH.exists():
        return []
    mtime = config.SEED_PATH.stat().st_mtime_ns
    if _cache["mtime"] != mtime:
        with closing(sqlite3.connect(config.SEED_PATH)) as con:
            rows = con.execute("SELECT id, masked, category, result_json FROM runs WHERE handoff=0 ORDER BY id").fetchall()
        _cache["rows"] = [{"id": r[0], "masked": r[1], "category": r[2], "result": json.loads(r[3] or "null")} for r in rows]
        _cache["mtime"] = mtime
    return _cache["rows"]


def norm(s):
    return re.sub(r"[\s.,!?~]+", "", s or "").lower()


def targets(s):
    return {k for k, rx in TARGETS.items() if re.search(rx, s, re.I)}


def evidence_ok(rec):
    """저장된 답의 근거 줄이 지금 문서에도 그대로 있는지 본다. 문서가 바뀌었으면 옛 답을 쓰지 않는다."""
    if rec["category"] not in docs.SCOPES or (rec["result"] or {}).get("kind") == "guide":
        return True
    ev = (rec["result"] or {}).get("evidence") or {}
    now = {l for s in docs.sections(docs.SCOPES[rec["category"]]) for l in s["lines"]}
    return bool(ev.get("lines")) and all(l in now for l in ev["lines"])


def find(text, llm, costs):
    """(기록 또는 None, 확신도, 표 목록, 걸린 시간 ms)"""
    recs = [r for r in records() if evidence_ok(r)
            and (r["category"] not in docs.SCOPES or targets(r["masked"]) == targets(text))]
    if not recs:
        return None, 0.0, None, 1
    same = next((r for r in recs if norm(r["masked"]) == norm(text)), None)
    if same:
        return same, 1.0, None, 1
    listing = "\n".join(f"{r['id']}. [{r['category']}] {r['masked']}" for r in recs)
    msgs = [{"role": "system", "content": config.prompt("recall").replace("{records}", listing)},
            {"role": "user", "content": text}]
    r = llm.call(model=config.MODEL_ROUTER, messages=msgs, temperature=config.VOTE_TEMPERATURE, n=config.VOTES,
                 json_mode=True, max_tokens=100)
    costs.append({"step": "비슷한 기록 찾기", "model": r.model, "prompt": r.usage["prompt"], "completion": r.usage["completion"],
                  "usd": cost_usd(r.model, r.usage), "ms": r.ms, "used": r.used})
    picks = [str(r.json(i).get("id") or 0) for i in range(len(r.contents))]
    top, k = Counter(picks).most_common(1)[0]
    rec = next((x for x in recs if str(x["id"]) == top), None)
    return rec, round(k / len(picks), 3), [p == top for p in picks], r.ms
