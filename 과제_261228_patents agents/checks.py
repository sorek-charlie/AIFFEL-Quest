"""점검과 종합에서 코드가 하는 계산: 근거 문장 대조, 숫자 대조, 다시 맡길지 판정, 운전 조건 범위, 요약 숫자 대조."""
import re

import config as C
from corpus import get_corpus

PARAMS = [
    ("전류밀도", r"전류\s*밀도|current\s*density"),
    ("전압", r"전압|voltage|인가"),
    ("전류", r"전류|current"),
    ("체류·반응 시간", r"체류|반응\s*시간|처리\s*시간|접촉\s*시간|HRT|시간"),
    ("pH", r"pH"),
    ("유량·유속", r"유량|유속|flow|공급량|처리량"),
    ("온도", r"온도"),
    ("주입량·농도", r"주입|투입|농도|첨가"),
    ("압력", r"압력|pressure"),
    ("자외선·오존", r"자외선|UV|오존|ozone"),
    ("제거율", r"제거|효율|removal"),
]


def canon(name: str) -> str:
    for c, pat in PARAMS:
        if re.search(pat, name or "", re.I):
            return c
    return (name or "기타").strip()[:12]


def check_row(row: dict, allowed: set | None) -> dict:
    cp = get_corpus()
    pid = (row.get("patent_id") or "").strip().upper()
    known = pid in cp.by_id
    q_ok = known and cp.quote_ok(pid, row.get("evidence", ""))
    nums = [cp.number_ok(pid, c.get("value", "")) for c in row.get("conditions", [])] if known else []
    nums = [n for n in nums if n is not None]
    return {
        "patent_id": pid, "known": known, "assigned": allowed is None or pid in allowed,
        "quote_ok": bool(q_ok), "num_total": len(nums), "num_ok": sum(1 for n in nums if n),
    }


def review_attempt(res: dict) -> dict:
    """워커 결과 하나를 점검한다. 계산할 수 있는 기준만 코드로 본다."""
    allowed = set(res["patent_ids"])
    checks = [check_row(r, allowed) for r in res["rows"]]
    rel = [c for c, r in zip(checks, res["rows"]) if r.get("relevant")]
    covered = {c["patent_id"] for c in checks if c["assigned"]}
    q_fail = sum(1 for c in rel if not c["quote_ok"]) / len(rel) if rel else 0.0
    n_tot = sum(c["num_total"] for c in rel)
    n_fail = (n_tot - sum(c["num_ok"] for c in rel)) / n_tot if n_tot else 0.0
    coverage = len(covered) / len(allowed) if allowed else 1.0
    reasons = []
    if res.get("error"):
        reasons.append(f"실행 오류: {res['error'][:120]}")
    if q_fail > C.REDO_QUOTE_FAIL:
        bad = [c["patent_id"] for c in rel if not c["quote_ok"]]
        reasons.append(f"근거 문장이 원문에 없음 {len(bad)}/{len(rel)}행 ({', '.join(bad[:6])}) — 도구가 보여 준 문장을 그대로 옮길 것")
    if coverage < C.REDO_MIN_COVERAGE:
        miss = sorted(allowed - covered)
        reasons.append(f"맡은 특허 중 행이 없는 것 {len(miss)}건 ({', '.join(miss[:6])})")
    if n_fail > C.REDO_QUOTE_FAIL:
        reasons.append(f"원문에 없는 숫자 {round(n_fail * 100)}% — 원문 숫자를 그대로 쓸 것")
    outsiders = [c["patent_id"] for c in checks if not c["assigned"]]
    return {"tid": res["tid"], "attempt": res["attempt"], "rows": len(res["rows"]), "relevant": len(rel),
            "quote_fail": round(q_fail, 2), "num_fail": round(n_fail, 2), "coverage": round(coverage, 2),
            "outsiders": outsiders, "redo": bool(reasons) and res["attempt"] <= C.MAX_REDO, "reasons": reasons,
            "row_checks": checks}


def latest(results: list[dict]) -> dict[str, dict]:
    last = {}
    for r in results:
        if r["tid"] not in last or r["attempt"] > last[r["tid"]]["attempt"]:
            last[r["tid"]] = r
    return last


def build_matrix(rows_with_src: list[tuple[dict, str]]) -> list[dict]:
    """(행, 출처 과제) 목록 → 특허 번호로 합친 표. 근거·숫자 대조 결과를 붙인다."""
    cp = get_corpus()
    out, seen = [], {}
    for row, src in rows_with_src:
        pid = (row.get("patent_id") or "").strip().upper()
        if pid not in cp.by_id:
            continue
        chk = check_row(row, None)
        rec = {**row, "patent_id": pid, "title": cp.by_id[pid]["title"], "source": src,
               "quote_ok": chk["quote_ok"], "num_ok": chk["num_ok"], "num_total": chk["num_total"]}
        rec["conditions"] = [{**c, "ok": cp.number_ok(pid, c.get("value", ""))} for c in row.get("conditions", [])]
        if pid in seen:          # 같은 특허를 두 워커가 냈으면 근거가 맞는 쪽을 남긴다
            i = seen[pid]
            if rec["quote_ok"] and not out[i]["quote_ok"]:
                out[i] = rec
            continue
        seen[pid] = len(out)
        out.append(rec)
    return out


def param_ranges(matrix: list[dict]) -> list[dict]:
    groups = {}
    for r in matrix:
        if not r.get("relevant"):
            continue
        for c in r["conditions"]:
            if not c.get("ok"):
                continue
            # 1,000 처럼 천 단위 쉼표가 든 수를 하나로 읽는다 (쉼표에서 끊으면 1과 0이 된다)
            nums = [float(x.replace(",", "")) for x in re.findall(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?", c["value"])]
            if not nums:
                continue
            key = (canon(c["name"]), (c.get("unit") or "").strip())
            g = groups.setdefault(key, {"param": key[0], "unit": key[1], "values": [], "patents": set()})
            g["values"] += nums
            g["patents"].add(r["patent_id"])
    out = []
    for g in groups.values():
        v = g["values"]
        out.append({"param": g["param"], "unit": g["unit"], "min": min(v), "max": max(v), "n_values": len(v),
                    "n_patents": len(g["patents"]), "patents": sorted(g["patents"])[:6]})
    out.sort(key=lambda x: (-x["n_patents"], x["param"]))
    return out


def fmt(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else str(x)


def table_text(matrix: list[dict], limit=70) -> str:
    lines = []
    for r in matrix[:limit]:
        if not r.get("relevant"):
            continue
        conds = ", ".join(f"{c['name']} {c['value']}{c.get('unit', '')}" for c in r["conditions"] if c.get("ok") is not False)
        tg = ", ".join(f"{t['substance']} {t['result']}" for t in r.get("targets", []))
        lines.append(f"{r['patent_id']} | {r['method']} | {r.get('process', '')} | {conds} | {tg}")
    return "\n".join(lines) or "(관련 특허 없음)"


def ranges_text(ranges: list[dict]) -> str:
    return "\n".join(f"{g['param']} ({g['unit'] or '단위 없음'}): {fmt(g['min'])} ~ {fmt(g['max'])}, 특허 {g['n_patents']}건 ({', '.join(g['patents'][:3])})"
                     for g in ranges) or "(원문에서 확인된 숫자 조건 없음)"


def summary_numbers(summary: str, matrix: list[dict], ranges: list[dict]) -> dict:
    """요약에 나온 숫자가 표나 범위에 있는지 코드로 확인한다(특허 번호·연도·목록 번호 제외)."""
    s = re.sub(r"KR\d{6,}[A-Z]\d?|10-\d{4}-\d{7}|10-\d{7}", " ", summary or "")
    s = re.sub(r"^\s*\d+[.)]\s", " ", s, flags=re.M)
    nums = [n for n in re.findall(r"\d+(?:\.\d+)?", s) if not (len(n) == 4 and n.startswith(("19", "20")))]
    pool = set()
    for r in matrix:
        for c in r.get("conditions", []):
            pool.update(re.findall(r"\d+(?:\.\d+)?", c.get("value", "")))
        for t in r.get("targets", []):
            pool.update(re.findall(r"\d+(?:\.\d+)?", t.get("result", "")))
    for g in ranges:
        pool.update({fmt(g["min"]), fmt(g["max"]), str(g["n_patents"]), str(g["n_values"])})
    pool.update(str(i) for i in range(0, 11))
    bad = [n for n in nums if n not in pool]
    return {"numbers": len(nums), "unmatched": sorted(set(bad))[:20], "ok_ratio": round(1 - len(bad) / len(nums), 3) if nums else 1.0}
