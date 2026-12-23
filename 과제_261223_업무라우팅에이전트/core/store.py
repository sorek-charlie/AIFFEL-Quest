"""실행 기록 저장 (SQLite 파일 하나: data/runs.db).

- runs: 실행마다 가린 문장, 범주, 확신도, 넘기기, 결과, 판단 과정
- handoffs: 사람에게 넘긴 입력과 담당자가 고른 정답
- costs: 호출마다 모델, 토큰, 비용, 시간
원래 문장(가리기 전)은 저장하지 않는다. runs.db는 저장소에 올리지 않는다(.gitignore).
"""
import csv
import json
import shutil
import sqlite3
import threading
from datetime import datetime

from .config import DATA, DB_PATH, KST, SEED_PATH

_lock = threading.Lock()
SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, masked TEXT, category TEXT, confidence REAL,
  source TEXT, handoff INTEGER, reason TEXT, result_json TEXT, trace_json TEXT, total_ms INTEGER,
  confirmed TEXT
);
CREATE TABLE IF NOT EXISTS handoffs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id INTEGER, ts TEXT, masked TEXT, reason TEXT,
  suggested TEXT, label TEXT, labeled_at TEXT
);
CREATE TABLE IF NOT EXISTS costs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id INTEGER, ts TEXT, step TEXT, model TEXT,
  prompt_tokens INTEGER, completion_tokens INTEGER, usd REAL, ms INTEGER
);
"""


# 나중에 더한 열 (이미 있는 runs.db에도 자동으로 더한다)
EXTRA_COLUMNS = {"origin": "TEXT", "expected": "TEXT", "checks_json": "TEXT", "votes_json": "TEXT", "extra": "TEXT"}
_migrated = False


def _db():
    global _migrated
    DATA.mkdir(exist_ok=True)
    if not DB_PATH.exists() and DB_PATH.name == "runs.db" and SEED_PATH.exists():
        shutil.copyfile(SEED_PATH, DB_PATH)  # 처음 켤 때는 기록 100건으로 시작한다
    con = sqlite3.connect(DB_PATH, timeout=10)
    con.executescript(SCHEMA)
    if not _migrated:
        have = {r[1] for r in con.execute("PRAGMA table_info(runs)")}
        for col, typ in EXTRA_COLUMNS.items():
            if col not in have:
                con.execute(f"ALTER TABLE runs ADD COLUMN {col} {typ}")
        con.commit()
        _migrated = True
    return con


def now():
    return datetime.now(KST).isoformat(timespec="seconds")


def save_run(state: dict, origin: str = "화면", expected: str = None) -> int:
    """origin: 화면(사람이 입력) / 케이스(cases.bat). expected: 케이스의 기대 항목."""
    with _lock, _db() as con:
        cur = con.execute(
            "INSERT INTO runs (ts, masked, category, confidence, source, handoff, reason, result_json, trace_json, total_ms,"
            " origin, expected, checks_json, votes_json, extra) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (now(), state.get("masked"), state.get("category"), state.get("confidence"), state.get("source"),
             int(bool(state.get("handoff"))), state.get("reason"), json.dumps(state.get("result"), ensure_ascii=False, default=str),
             json.dumps(state.get("trace"), ensure_ascii=False), state.get("total_ms"), origin, expected,
             json.dumps(state.get("checks") or [], ensure_ascii=False), json.dumps(state.get("votes"), ensure_ascii=False),
             state.get("extra") or ""))
        run_id = cur.lastrowid
        for c in state.get("costs", []):
            con.execute("INSERT INTO costs (run_id, ts, step, model, prompt_tokens, completion_tokens, usd, ms) VALUES (?,?,?,?,?,?,?,?)",
                        (run_id, now(), c["step"], c["model"], c["prompt"], c["completion"], c.get("usd"), c["ms"]))
        if state.get("handoff"):
            con.execute("INSERT INTO handoffs (run_id, ts, masked, reason, suggested) VALUES (?,?,?,?,?)",
                        (run_id, now(), state.get("masked"), state.get("reason"), state.get("category")))
        return run_id


def list_handoffs(limit=50):
    with _db() as con:
        con.row_factory = sqlite3.Row
        rows = con.execute("SELECT * FROM handoffs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]


def label_handoff(run_id: int, label: str):
    """담당자가 고른 정답을 기록하고, 평가셋 후보(data/candidates.csv)에 가린 문장으로 쌓는다."""
    with _lock, _db() as con:
        row = con.execute("SELECT masked FROM handoffs WHERE run_id=?", (run_id,)).fetchone()
        if not row:
            return False
        con.execute("UPDATE handoffs SET label=?, labeled_at=? WHERE run_id=?", (label, now(), run_id))
    path = DATA / "candidates.csv"
    new = not path.exists()
    with path.open("a", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["ts", "masked_text", "label", "run_id"])
        w.writerow([now(), row[0], label, run_id])
    return True


def get_run(run_id: int):
    with _db() as con:
        con.row_factory = sqlite3.Row
        r = con.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        return dict(r) if r else None


def confirm_run(run_id: int):
    """사람이 '등록/추가' 버튼을 눌렀을 때만 캘린더·지출 기록(CSV)에 쓴다."""
    run = get_run(run_id)
    if not run or run["handoff"]:
        return None, "확인할 수 없는 실행입니다."
    if run["confirmed"]:
        return run["confirmed"], "이미 기록했습니다."
    res = json.loads(run["result_json"] or "null") or {}
    kind = res.get("kind")
    if kind == "schedule":
        path, row, head = DATA / "calendar.csv", [res.get("date"), res.get("time"), res.get("title"), res.get("place"), " ".join(res.get("attendees") or []), run_id], ["date", "time", "title", "place", "attendees", "run_id"]
    elif kind == "expense":
        path, row, head = DATA / "expenses.csv", [res.get("date"), res.get("amount"), res.get("vendor"), res.get("account"), res.get("payment"), run_id], ["date", "amount", "vendor", "account", "payment", "run_id"]
    else:
        return None, "기록할 것이 없는 범주입니다."
    new = not path.exists()
    with _lock:
        with path.open("a", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(head)
            w.writerow(row)
        with _db() as con:
            con.execute("UPDATE runs SET confirmed=? WHERE id=?", (path.name, run_id))
    return path.name, f"{path.name}에 한 줄 추가했습니다."


# ── 지난 기록
DAYS = "월화수목금토일"


def _md(iso):
    try:
        from datetime import date
        d = date.fromisoformat(str(iso)[:10])
        return f"{d.month}월 {d.day}일({DAYS[d.weekday()]})"
    except (ValueError, TypeError):
        return "날짜 없음"


def summary(category, handoff, reason, res):
    """목록 한 줄에 보일 결과 요약."""
    if handoff:
        return "넘김 · " + (reason or "")
    res = res or {}
    k = res.get("kind")
    if k == "schedule":
        return f"{_md(res.get('date'))} {res.get('time') or ''} · {res.get('title') or ''}"
    if k == "expense":
        a = res.get("amount")
        return f"{a:,}원 · {res.get('account')} · {res.get('payment')}" if isinstance(a, int) else "금액 없음"
    if k == "guide":
        return (res.get("answer") or [""])[0]
    if k == "grant":
        ans = (res.get("answer") or [""])[0]
        return f"{ans} {res.get('cite') or ''}".strip()
    if k == "equip":
        return f"{res.get('key')} · 점검 {len(res.get('steps') or [])}단계 · {res.get('cite') or ''}"
    return ""


def list_history(limit=20, categories=None):
    """항목별로 최근 기록 limit개씩. 같은 문장은 가장 최근 것 하나만 보인다(기록 자체는 모두 남는다)."""
    from .config import LABELS
    out = {}
    with _db() as con:
        con.row_factory = sqlite3.Row
        for c in categories or LABELS:
            rows = con.execute("SELECT id, ts, masked, category, confidence, source, handoff, reason, result_json, total_ms,"
                               " origin, expected, confirmed FROM runs WHERE id IN"
                               " (SELECT MAX(id) FROM runs GROUP BY masked) AND category=? ORDER BY id DESC LIMIT ?", (c, limit)).fetchall()
            total = con.execute("SELECT COUNT(*) FROM runs WHERE id IN (SELECT MAX(id) FROM runs GROUP BY masked) AND category=?", (c,)).fetchone()[0]
            items = []
            for r in rows:
                res = json.loads(r["result_json"] or "null")
                items.append({"id": r["id"], "ts": r["ts"], "masked": r["masked"], "category": r["category"],
                              "confidence": r["confidence"], "source": r["source"], "handoff": bool(r["handoff"]),
                              "summary": summary(r["category"], r["handoff"], r["reason"], res), "total_ms": r["total_ms"],
                              "origin": r["origin"] or "화면", "expected": r["expected"], "confirmed": r["confirmed"]})
            out[c] = {"total": total, "items": items}
    return out


def run_as_api(run_id: int):
    """저장한 실행을 화면이 그리는 모양(RouteResult)으로 돌려준다."""
    r = get_run(run_id)
    if not r:
        return None
    with _db() as con:
        cs = con.execute("SELECT prompt_tokens, completion_tokens, usd, ms FROM costs WHERE run_id=?", (run_id,)).fetchall()
    usd = [c[2] for c in cs if c[2] is not None]
    return {
        "run_id": r["id"], "category": r["category"], "confidence": r["confidence"], "source": r["source"],
        "votes": json.loads(r.get("votes_json") or "null"), "handoff": bool(r["handoff"]), "reason": r["reason"] or "",
        "extra": r.get("extra") or "", "masked": r["masked"], "result": json.loads(r["result_json"] or "null"),
        "checks": json.loads(r.get("checks_json") or "[]"), "trace": json.loads(r["trace_json"] or "[]"),
        "cost": {"calls": len(cs), "prompt_tokens": sum(c[0] for c in cs), "completion_tokens": sum(c[1] for c in cs),
                 "usd": round(sum(usd), 6) if len(usd) == len(cs) else None, "llm_ms": sum(c[3] for c in cs)},
        "total_ms": r["total_ms"], "replay": {"ts": r["ts"], "origin": r.get("origin") or "화면", "expected": r.get("expected")},
        "confirmed": r["confirmed"],
    }
