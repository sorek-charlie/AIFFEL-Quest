"""범주별 처리와 결과 검증.

범주마다 다른 것: 읽는 근거, 부르는 도구, 결과 형식, 쓰는 모델.
  일정      근거 없음(입력+오늘 날짜)       create_event 도구   일정 카드        소형
  지출      docs/expense_codes.md           append_expense 도구 지출 한 줄       소형
  지원사업  docs/grants/ 안의 조항만        search_docs 도구    근거 달린 답     중형
  설비 기술 docs/manual/ 안의 장만          search_docs 도구    점검 순서+안전   대형
도구는 모델이 부르지만, 실제 기록(캘린더·지출 CSV)은 사람이 화면에서 버튼을 누를 때만 한다.
검증은 코드로 한다: 금액·날짜·시간은 입력과, 숫자는 근거 문서와 대조한다.
"""
import json
import re

from . import config, docs, rules
from .llm import cost_usd

WEEK = config.DAY_NAMES

CREATE_EVENT = {"type": "function", "function": {
    "name": "create_event", "description": "일정 카드를 만든다. 실제 등록은 사람이 확인 버튼을 누를 때 한다.",
    "parameters": {"type": "object", "properties": {
        "title": {"type": "string", "description": "짧은 제목"},
        "date": {"type": ["string", "null"], "description": "YYYY-MM-DD, 메시지에 없으면 null"},
        "time": {"type": ["string", "null"], "description": "HH:MM 24시간제, 메시지에 없으면 null"},
        "place": {"type": ["string", "null"]},
        "attendees": {"type": "array", "items": {"type": "string"}}},
        "required": ["title", "date", "time", "place", "attendees"]}}}

APPEND_EXPENSE = {"type": "function", "function": {
    "name": "append_expense", "description": "지출 기록 한 줄을 만든다. 실제 추가는 사람이 확인 버튼을 누를 때 한다.",
    "parameters": {"type": "object", "properties": {
        "amount": {"type": ["integer", "null"], "description": "원 단위 정수"},
        "date": {"type": "string", "description": "YYYY-MM-DD"},
        "vendor": {"type": "string"},
        "account": {"type": "string", "enum": docs.ACCOUNTS},
        "payment": {"type": "string", "enum": ["법인카드", "카드", "현금", "계좌이체", "확인 필요"]}},
        "required": ["amount", "date", "vendor", "account", "payment"]}}}

SEARCH_DOCS = {"type": "function", "function": {
    "name": "search_docs", "description": "이 범주에 연결된 문서 폴더에서 질문에 맞는 부분(조항·장)을 찾는다.",
    "parameters": {"type": "object", "properties": {"query": {"type": "string", "description": "찾을 내용"}},
                   "required": ["query"]}}}


def _force(name):
    return {"type": "function", "function": {"name": name}}


def _record(costs, step, r):
    costs.append({"step": step, "model": r.model, "prompt": r.usage["prompt"], "completion": r.usage["completion"],
                  "usd": cost_usd(r.model, r.usage), "ms": r.ms, "used": r.used})


def _fill(tpl, **kw):
    for k, v in kw.items():
        tpl = tpl.replace("{" + k + "}", str(v))
    return tpl


def _nospace(s):
    return re.sub(r"\s+", "", s or "")


def _check(name, ok, note=""):
    return {"name": name, "ok": bool(ok), "note": note}


def _calendar(today):
    """'다음 주 목요일' 같은 말을 모델이 세지 않고 찾아 읽도록 날짜표를 준다."""
    from datetime import timedelta
    monday = today - timedelta(days=today.weekday())
    return "\n".join(f"{name}: " + ", ".join(f"{WEEK[i]} {(monday + timedelta(days=w * 7 + i)).isoformat()}" for i in range(7))
                     for w, name in enumerate(["이번 주", "다음 주"]))


# ── 일정
def schedule(text, llm, costs, feedback=""):
    today = config.today()
    sys = _fill(config.prompt("handle_schedule"), today=today.isoformat(), weekday=WEEK[today.weekday()])
    sys += "\n\n## 날짜표\n" + _calendar(today)
    msgs = [{"role": "system", "content": sys}, {"role": "user", "content": text + feedback}]
    r = llm.call(model=config.MODEL_SMALL, messages=msgs, tools=[CREATE_EVENT], tool_choice=_force("create_event"), max_tokens=400)
    _record(costs, "일정 처리", r)
    a = r.tool_calls[0]["args"] if r.tool_calls else r.json()
    res = {"kind": "schedule", "title": (a.get("title") or "일정").strip(), "date": a.get("date"), "time": a.get("time"),
           "place": a.get("place") or "—", "attendees": a.get("attendees") or [], "tool": "create_event",
           "model": config.model_tier(config.MODEL_SMALL), "model_id": config.MODEL_SMALL}
    res["who"] = ", ".join(res["attendees"]) or "—"
    checks, need = [], []
    rd, rt = rules.parse_date(text, today), rules.parse_time(text)
    if not res["date"]:
        need.append("날짜")
    elif rd:
        checks.append(_check("날짜가 입력과 같음", res["date"] == rd.isoformat(), f"입력 {rd.isoformat()} / 결과 {res['date']}"))
    else:
        checks.append(_check("입력에 날짜 표현이 있음", re.search(r"\d|요일|욜|내일|모레|오늘|어제|주", text), res["date"]))
    if not res["time"]:
        need.append("시간")
    elif rt:
        checks.append(_check("시간이 입력과 같음", res["time"] == rt, f"입력 {rt} / 결과 {res['time']}"))
    else:
        h = int(str(res["time"]).split(":")[0]) if re.match(r"\d{1,2}:\d{2}", str(res["time"])) else -1
        checks.append(_check("입력에 시간 숫자가 있음", str(h) in text or str(h - 12) in text, res["time"]))
    for p in res["attendees"]:
        checks.append(_check("참석자가 입력에 있음", "[이름]" in p or _nospace(p) in _nospace(text), p))
    res["need"] = need
    res["evidence"] = {"file": "입력 문장 + 오늘 날짜", "lines": [f"오늘: {today.isoformat()} ({WEEK[today.weekday()]})",
                       f"찾은 값: {res['date'] or '날짜 없음'} · {res['time'] or '시간 없음'}"], "mark": 1}
    handoff = f"입력에 {' · '.join(need)} 정보가 없음 — 짐작하지 않음" if need else None
    return res, checks, handoff


# ── 지출
def expense(text, llm, costs, feedback=""):
    today = config.today()
    sys = _fill(config.prompt("handle_expense"), today=today.isoformat(), weekday=WEEK[today.weekday()], codes=docs.expense_codes())
    msgs = [{"role": "system", "content": sys}, {"role": "user", "content": text + feedback}]
    r = llm.call(model=config.MODEL_SMALL, messages=msgs, tools=[APPEND_EXPENSE], tool_choice=_force("append_expense"), max_tokens=400)
    _record(costs, "지출 처리", r)
    a = r.tool_calls[0]["args"] if r.tool_calls else r.json()
    amt = a.get("amount")
    try:
        amt = int(amt) if amt is not None else None
    except (TypeError, ValueError):
        amt = None
    res = {"kind": "expense", "amount": amt, "date": a.get("date") or today.isoformat(), "vendor": a.get("vendor") or "확인 필요",
           "account": a.get("account") or "확인 필요", "payment": a.get("payment") or "확인 필요",
           "tool": "append_expense", "model": config.model_tier(config.MODEL_SMALL), "model_id": config.MODEL_SMALL}
    res.update(amt=res["amount"], acct=res["account"], pay=res["payment"])
    checks = []
    ra, rd = rules.amount_of(text), rules.parse_date(text, today)
    if amt is None:
        return res, checks, "금액을 찾지 못함 — 짐작하지 않음"
    if ra:
        checks.append(_check("금액이 입력과 같음", amt == ra, f"입력 {ra:,} / 결과 {amt:,}"))
    else:
        checks.append(_check("입력에 금액 숫자가 있음", re.search(r"\d", text), f"{amt:,}"))
    checks.append(_check("날짜가 입력과 같음", res["date"] == (rd or today).isoformat(), f"입력 {(rd or today).isoformat()} / 결과 {res['date']}"))
    checks.append(_check("계정과목이 표에 있음", res["account"] in docs.ACCOUNTS, res["account"]))
    v = res["vendor"]
    checks.append(_check("거래처를 지어내지 않음", "확인 필요" in v or _nospace(v) in _nospace(text), v))
    ev_lines, head = [], None
    for line in docs.expense_codes().splitlines():
        if line.startswith("## "):
            head = line[3:].strip()
            if head != "처리 규칙":
                ev_lines.append(head + ":")
        elif line.startswith("- ") and head and head != "처리 규칙":
            ev_lines[-1] += (" " if ev_lines[-1].endswith(":") else ", ") + line[2:].strip()
    mark = next((i for i, h in enumerate(ev_lines) if h.startswith(res["account"] + ":")), 0)
    res["evidence"] = {"file": "docs/expense_codes.md · 계정과목 표 · 견본", "lines": ev_lines, "mark": mark}
    if amt > config.EXPENSE_LIMIT:
        return res, checks, f"지출 {config.EXPENSE_LIMIT // 10000}만 원 초과 — 사람이 확인"
    return res, checks, None


# ── 지원사업 · 설비 기술 (문서 검색 도구를 쓰는 처리)
def _doc_answer(text, category, llm, costs, feedback):
    model = config.MODEL_MEDIUM if category == "지원사업" else config.MODEL_LARGE
    sys = config.prompt("handle_grant" if category == "지원사업" else "handle_equip")
    msgs = [{"role": "system", "content": sys}, {"role": "user", "content": text + feedback}]
    r1 = llm.call(model=model, messages=msgs, tools=[SEARCH_DOCS], tool_choice=_force("search_docs"), max_tokens=200)
    _record(costs, f"{category} 검색 요청", r1)
    if r1.tool_calls:
        call = r1.tool_calls[0]
        query = call["args"].get("query") or text
    else:
        call, query = {"id": "call_local", "args": {"query": text}}, text
    found = docs.search_docs(query, category)
    seen = {(f["file"], f["section"]) for f in found}
    for f in docs.search_docs(text, category):  # 모델의 검색어가 빗나가도 원래 문장으로 한 번 더 찾는다
        if (f["file"], f["section"]) not in seen and len(found) < 4:
            found.append(f)
            seen.add((f["file"], f["section"]))
    tool_text = docs.as_tool_text(found)
    msgs += [{"role": "assistant", "content": None, "tool_calls": [{"id": call["id"], "type": "function",
              "function": {"name": "search_docs", "arguments": json.dumps({"query": query}, ensure_ascii=False)}}]},
             {"role": "tool", "tool_call_id": call["id"], "content": tool_text}]
    r2 = llm.call(model=model, messages=msgs, tools=[SEARCH_DOCS], tool_choice="none", json_mode=True, max_tokens=700)
    _record(costs, f"{category} 답 작성", r2)
    return r2.json(), found, query, model


def _evidence(found, cited, answer_text):
    sec = cited or (found[0] if found else None)
    if not sec:
        return None
    ag = docs._grams(answer_text)
    lines = sec["lines"][:5]
    mark = max(range(len(lines)), key=lambda i: len(docs._grams(lines[i]) & ag)) if lines else 0
    return {"file": f"{sec['file']} · §{sec['section']} · 견본", "lines": lines, "mark": mark}


def _find_cited(found, file, section):
    sec_num = re.match(r"§?\s*(\d+)", section or "")
    for f in found:
        same_file = not file or file.split("/")[-1] in f["file"]
        if same_file and section and (section.replace("§", "").strip() in f["section"] or f["section"] in section
                                      or (sec_num and f["section"].startswith(sec_num.group(1) + "."))):
            return f
    return None


def _number_check(answer_text, found, text):
    allowed = rules.numbers_in(text)
    for f in found:
        allowed |= rules.numbers_in(" ".join(f["lines"]) + " " + f["doc"] + " " + f["section"])
    extra = sorted(n for n in rules.numbers_in(answer_text) if n not in allowed)
    return _check("답의 숫자가 근거에 있음", not extra, "근거에 없는 숫자: " + ", ".join(extra) if extra else "모두 있음")


def _other_program(program, cited):
    """질문에 나온 사업 이름이 근거 공고의 이름과 한 조각도 겹치지 않으면 다른 사업이다."""
    name = re.sub(r"경기도|정부|올해|내년|지원|사업|공고|신청|자금|\d+년?|\s", "", program or "")
    return bool(cited and len(name) >= 2 and not docs._grams(name) & docs._grams(cited["doc"]))


def grant(text, llm, costs, feedback=""):
    a, found, query, model = _doc_answer(text, "지원사업", llm, costs, feedback)
    answer = [s for s in (a.get("answer") or []) if isinstance(s, str) and s.strip()]
    cited = _find_cited(found, a.get("file", ""), a.get("section", ""))
    res = {"kind": "grant", "answer": answer, "cite": f"§{cited['section']}" if cited else (a.get("section") or ""),
           "file": cited["file"] if cited else a.get("file"), "query": query, "used_lines": a.get("used_lines") or [],
           "tool": f'search_docs("{query}")', "model": config.model_tier(model), "model_id": model}
    res["evidence"] = _evidence(found, cited, " ".join(answer))
    if not answer or "근거 없음" in (a.get("section") or ""):
        return res, [], "공고 문서에서 답을 찾지 못함 — 짐작하지 않음"
    if _other_program(a.get("program"), cited):
        return dict(res, answer=[]), [], f"등록된 공고에서 '{a['program']}'을(를) 찾지 못함 — 짐작하지 않음"
    checks = [_check("근거 조항이 검색 결과에 있음", cited, a.get("section", "")), _number_check(" ".join(answer), found, text)]
    return res, checks, None


def equip(text, llm, costs, feedback=""):
    a, found, query, model = _doc_answer(text, "설비 기술", llm, costs, feedback)
    steps = [s for s in (a.get("steps") or []) if isinstance(s, str) and s.strip()]
    cited = _find_cited(found, a.get("file", ""), a.get("section", ""))
    res = {"kind": "equip", "key": a.get("key") or "설비", "steps": steps, "caution": a.get("caution") or "",
           "cite": f"§{cited['section']}" if cited else (a.get("section") or ""), "file": cited["file"] if cited else a.get("file"),
           "query": query, "used_lines": a.get("used_lines") or [], "tool": f'search_docs("{query}")',
           "model": config.model_tier(model), "model_id": model}
    res["evidence"] = _evidence(found, cited, " ".join(steps))
    if not steps or "근거 없음" in (a.get("section") or ""):
        return res, [], "매뉴얼에서 답을 찾지 못함 — 짐작하지 않음"
    checks = [_check("근거 장이 검색 결과에 있음", cited, a.get("section", "")),
              _number_check(" ".join(steps + [res["caution"]]), found, text),
              _check("점검 순서 2~4개", 2 <= len(steps) <= 4, f"{len(steps)}개"),
              _check("안전 주의가 있음", res["caution"].strip(), res["caution"][:30])]
    return res, checks, None


HANDLERS = {"일정": schedule, "지출": expense, "지원사업": grant, "설비 기술": equip}
