"""비슷한 기록 찾기 (data/history_seed.db, 서로 다른 100건).

새 메시지가 저장된 기록과 '같은 것을 묻는' 문장이면 그 기록을 쓴다.
- 글자가 같은 문장(띄어쓰기 · 끝 문장부호 무시): LLM을 부르지 않고 저장된 결과를 그대로 돌려준다. 지난 기록(runs.db)에서도 찾는다.
  단, "내일"처럼 가리키는 날짜가 달라졌으면 다시 처리한다.
- 비슷한 문장, 지원사업 · 설비 기술 · 범위 밖: 저장된 답을 그대로 돌려준다. 근거 줄이 지금 문서에도 있을 때만 쓴다.
- 비슷한 문장, 일정 · 지출: 범주만 가져오고, 날짜 · 금액은 새 메시지로 다시 처리한다(저장된 값을 베끼지 않음).
글자가 비슷한 것만으로는 고르지 않는다. '수질개선 사업 마감'과 '스마트공장 사업 마감'은 글자는 비슷해도 답이 다르다.
그래서 글자가 똑같지 않으면 LLM에게 여러 번 물어, 같은 기록을 고른 비율을 확신도로 쓴다.
"""
import json
import re
import sqlite3
from collections import Counter
from contextlib import closing

from . import config, docs, rules
from .llm import cost_usd

# 사업 · 설비 이름. 이름이 다르면 답도 다르므로 LLM에게 묻기 전에 코드로 뺀다.
TARGETS = {
    "스마트공장": r"스마트\s*공장", "수출 바우처": r"바우처", "중진공": r"중진공|중소벤처기업진흥공단", "수질개선": r"수질\s*개선",
    "RO": r"(?<![A-Za-z])RO(?![A-Za-z])|역삼투", "UV": r"(?<![A-Za-z])UV(?![A-Za-z])|자외선", "전기분해": r"전기\s*분해|전극", "펌프·유량": r"펌프|유량",
}

_cache = {"mtime": None, "rows": []}


def _read(path, order):
    with closing(sqlite3.connect(path, timeout=10)) as con:
        rows = con.execute(f"SELECT id, masked, category, result_json, checks_json FROM runs WHERE handoff=0 ORDER BY {order}").fetchall()
    return [{"id": r[0], "masked": r[1], "category": r[2], "result": json.loads(r[3] or "null"), "checks": json.loads(r[4] or "[]")}
            for r in rows]


def records():
    """저장된 기록 [{id, masked, category, result}]. 파일이 바뀌면 다시 읽는다."""
    if not config.SEED_PATH.exists():
        return []
    mtime = config.SEED_PATH.stat().st_mtime_ns
    if _cache["mtime"] != mtime:
        _cache["rows"] = _read(config.SEED_PATH, "id")
        _cache["mtime"] = mtime
    return _cache["rows"]


def norm(s):
    """띄어쓰기와 문장부호를 뺀다. 숫자 사이의 점 · 쉼표는 남긴다(1.5만 원과 15만 원은 다르다)."""
    s = re.sub(r"(?<=\d),(?=\d{3})", "", s or "")
    return re.sub(r"\s+|[!?~]|(?<!\d)[.,]|[.,](?!\d)", "", s).lower()


def targets(s):
    return {k for k, rx in TARGETS.items() if re.search(rx, s, re.I)}


def evidence_ok(rec):
    """저장된 답의 근거 줄이 지금 문서에도 그대로 있는지 본다. 문서가 바뀌었으면 옛 답을 쓰지 않는다."""
    if rec["category"] not in docs.SCOPES or (rec["result"] or {}).get("kind") == "guide":
        return True
    ev = (rec["result"] or {}).get("evidence") or {}
    now = {l for s in docs.sections(docs.SCOPES[rec["category"]]) for l in s["lines"]}
    return bool(ev.get("lines")) and all(l in now for l in ev["lines"])


def date_ok(rec, text):
    """일정 · 지출의 저장된 날짜가 오늘 읽어도 같은 날인지 본다('내일'은 날마다 다른 날이다)."""
    if rec["category"] not in ("일정", "지출"):
        return True
    today = config.today()
    d = rules.parse_date(text, today) or (today if rec["category"] == "지출" else None)
    return d is not None and (rec["result"] or {}).get("date") == d.isoformat()


def exact(text):
    """글자가 같은 기록. 기록 100건을 먼저, 없으면 지난 기록에서 가장 최근 것을 찾는다."""
    key = norm(text)
    rows = records()
    if not any(norm(r["masked"]) == key for r in rows) and config.DB_PATH.exists():
        try:
            rows = _read(config.DB_PATH, "id DESC")
        except sqlite3.Error:
            rows = []
    return next((r for r in rows if r["result"] and norm(r["masked"]) == key and evidence_ok(r) and date_ok(r, text)), None)


def _listing(text, recs):
    """일정 · 지출은 범주를 아는 데만 쓰므로 글자가 가장 비슷한 5건씩만 보여 준다."""
    q = docs._grams(text)
    keep = [r for r in recs if r["category"] not in ("일정", "지출")]
    for c in ("일정", "지출"):
        keep += sorted((r for r in recs if r["category"] == c), key=lambda r: -len(q & docs._grams(r["masked"])))[:5]
    return keep


def _line(r):
    res = r["result"] or {}
    ans = " ".join(res.get("answer") or res.get("steps") or [])[:120]
    return f"{r['id']}. [{r['category']}] {r['masked']}" + (f" → 저장된 답: {ans}" if ans else "")


def find(text, llm, costs):
    """(기록 또는 None, 확신도, 표 목록, 걸린 시간 ms)"""
    recs = [r for r in records() if evidence_ok(r)
            and (r["category"] not in docs.SCOPES or targets(r["masked"]) == targets(text))]
    if not recs:
        return None, 0.0, None, 1
    recs = _listing(text, recs)
    listing = "\n".join(_line(r) for r in recs)
    msgs = [{"role": "system", "content": config.prompt("recall").replace("{records}", listing)},
            {"role": "user", "content": text}]
    r = llm.call(model=config.MODEL_ROUTER, messages=msgs, temperature=config.VOTE_TEMPERATURE, n=config.VOTES,
                 json_mode=True, max_tokens=200)
    costs.append({"step": "비슷한 기록 찾기", "model": r.model, "prompt": r.usage["prompt"], "completion": r.usage["completion"],
                  "usd": cost_usd(r.model, r.usage), "ms": r.ms, "used": r.used})
    by_id = {str(x["id"]): x for x in recs}
    picks = []
    for i in range(len(r.contents)):
        j = r.json(i)
        k = str(j.get("id") or 0)
        # 번호와 적은 문장이 다르면 잘못 고른 표로 본다
        picks.append(k if k in by_id and norm(by_id[k]["masked"]) in norm(str(j.get("record"))) else "0")
    top, k = Counter(picks).most_common(1)[0]
    rec = next((x for x in recs if str(x["id"]) == top), None)
    return rec, round(k / len(picks), 3), [p == top for p in picks], r.ms
