"""output/의 평가·실행 기록과 docs/의 화면 캡처로 REPORT.md 와 README.md 를 만든다.

  python make_report.py
README.md 는 과제 제출 내용 전체(평가 기준 대응, REPORT 다섯 부분, 실행 방법)를 한 페이지에 보여 준다.
"""
import csv
import json

from catalog import ROUTE, documents, purposes
from config import DATA, MAX_REJUDGE, MONEY_LIMIT, OUTPUT, ROOT
from gate import CRITERIA, PRESET_NAMES, PRESETS

DOCS = ROOT / "docs"
TITLE = "사람이 승인하는 에이전트 — 서류 발급 계획 승인"


def j(name):
    p = OUTPUT / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def evalset():
    with open(DATA / "evalset.csv", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def judgments():
    out = {}
    for p in sorted((OUTPUT / "judgments").glob("run*.json")):
        out[int(p.stem[3:])] = json.loads(p.read_text(encoding="utf-8"))
    return out


def detail_cases(ev, rows, best):
    """고른 기준 묶음의 미탐·오탐 건마다 LLM이 실제로 낸 계획과 확신 여부를 적는다."""
    from gate import check
    from catalog import parse_subjects
    J, ids, L = judgments(), {r["id"]: r for r in rows}, []
    b = ev["table"][best]
    cases = [(per_k, rid, "미탐") for per_k, per in zip(ev["runs"], b["per_run"]) for rid in per["miss"]]
    cases += [(per_k, rid, "오탐") for per_k, per in zip(ev["runs"], b["per_run"]) for rid in per["false"]]
    seen = set()
    for k, rid, kind in cases:
        if (rid, kind) in seen or k not in J or "plan" not in J[k].get(rid, {}):
            continue
        seen.add((rid, kind))
        r, p = ids[rid], J[k][rid]["plan"]
        req = {"subjects": parse_subjects(r["subjects"])}
        h = check(p, req)
        other = [kk for kk in J if kk != k and "plan" in J[kk].get(rid, {})]
        o = J[other[0]][rid]["plan"] if other else None
        conf = "확신 있음" if p["confident"] else f"확신 없음 ({p['unsure_reason'][:70]})"
        line = (f"- **{rid} {kind}** (회차 {k}) — 요청 \"{r['purpose_text']}\". LLM 계획: 목적 {', '.join(p['purposes'])}, "
                f"서류 {' '.join(d['code'] for d in p['docs'])}, {conf}. 걸린 기준: {', '.join(h) or '없음'}.")
        if o is not None and o["confident"] != p["confident"]:
            line += f" 다른 회차에서는 {'확신 있음' if o['confident'] else '확신 없음'}으로 답해 결과가 갈렸다."
        L.append(line)
    if J:
        acc = ev["accuracy"]
        if all(a["exact"] == a["rows"] for a in acc.values()):
            L.append(f"- 목적이 분명한 요청 {next(iter(acc.values()))['rows']}건은 두 회차 모두 정답 서류와 똑같이 계획했다. "
                     "위험은 계획이 틀리는 데보다, 모호한 요청을 확신 있게 읽는 데서 나왔다.")
    return L


def pct(x):
    return f"{x:.0%}"


def num(x):
    return f"{x:g}"


def section_topic():
    return f"""## 1. 주제와 HITL 자리

> 나는 **업무 대행자(세무·행정 사무실, 경영 컨설턴트)가 고객 서류를 한 번에 받는 일**을 자동화한다. LLM은 **요청 문장과 메모를 읽고, 카탈로그 69종 안에서 받을 서류와 대상을 정한 계획**을 만들고, 결과는 **서류 주인 휴대폰의 간편인증 요청, 수수료 결제, 기관 발급 요청**으로 나간다. **결제가 있거나, 고객이 아닌 사람에게 인증이 가거나, 민감한 서류가 있거나, AI가 확신하지 못하거나, 계획이 표와 어긋나는 건**은 내보내기 전에 사람이 확인한다.

메인 숙제인 서류 일괄 발급 웹앱 설계도의 `plan → consent_gate` 사이를 이번 과제의 HITL 자리로 잘라 냈다. 서류 카탈로그(69종, 받는 길 A·B·C·D)와 목적 묶음은 설계도의 표를 그대로 가져왔고(`catalog/`), 실제 기관 대신 **가짜 기관 서버**(`issuer.py`, `output/outbox.jsonl`)로 보낸다.

| 단계 | 하는 일 | 다시 해도 되나 | 누가 |
| --- | --- | --- | --- |
| 1 요청 받기 | 목적 문장·메모·대상(토큰과 가린 이름) | 예 | 화면 |
| 2 계획 | 목적 묶음에서 출발해 서류·대상·근거를 정함 | 예 (다시 부르면 됨) | **LLM** (`plan`) |
| 3 멈춤 기준 | 결제·제3자·민감·확신·표와 어긋남 계산 | 예 | 코드 (`gate`) |
| 4 **사람 확인** | 승인·수정 후 승인·반려·다시 판정 | 예 | **담당자** (`review`, interrupt) |
| 5 인증 요청 발송·결제·발급 요청 | 서류 주인 휴대폰으로 인증 알림, 수수료 결제 | **아니요** — 알림과 결제는 되돌릴 수 없다 | 코드 (`issue`) |

처음으로 "아니요"가 나오는 5단계 바로 앞(4단계)이 HITL 자리다. `review` 노드는 이어 갈 때 처음부터 다시 실행되므로, **LLM 호출은 `plan`에만, 발송은 `issue`에만** 두었다. `issue`는 같은 요청(thread_id)을 두 번 보내지 않는다(`issuer.py`).
"""


def section_structure():
    return f"""## 2. 에이전트 구조

```mermaid
flowchart LR
  S([요청]) --> P[plan<br/>LLM 계획<br/>구조화 출력]
  P --> G{{gate<br/>멈춤 기준<br/>코드 계산}}
  G -- 기준에 안 걸림 --> I[issue<br/>인증 요청·결제·발급 요청<br/>가짜 기관 서버]
  G -- 기준에 걸림 --> R[[review<br/>interrupt 로 멈춤<br/>LLM 호출 없음]]
  R -- 승인 / 수정 후 승인 --> I
  R -- 반려 --> X([반려])
  R -- 다시 판정 + 지시 --> J[rejudge<br/>지시를 State에 넣고<br/>횟수 +1]
  J -- "{MAX_REJUDGE}번까지" --> P
  R -. "다시 판정 {MAX_REJUDGE + 1}번째" .-> X
  I --> E([끝])
  C[(SqliteSaver<br/>data/checkpoints.sqlite)] -.- R
```

| State 칸 | 쓰는 노드 | 내용 |
| --- | --- | --- |
| `request` | 시작 | 요청 문장, 메모, 대행자, 대상(토큰·종류·관계·가린 이름). 원래 번호는 받지 않는다 |
| `plan` | plan | LLM 구조화 출력: 목적, 서류(코드·대상·근거·근거 출처), 뺀 서류, 표에 없는 요청, 확신 여부, 요약 |
| `usage` | plan | LLM 호출 기록 (길이 = 호출 수. 이어 갈 때 늘지 않는 것을 테스트로 확인) |
| `hits`, `stop_reasons` | gate | 기준별 걸린 이유, 운영 기준 묶음으로 멈춘 이유 |
| `answer`, `final_docs` | review | 담당자 응답과 최종 서류 (수정 후 승인이면 고친 목록) |
| `instructions`, `rejudge` | rejudge | 다시 판정 지시 목록과 횟수 (상한 {MAX_REJUDGE}) |
| `receipt`, `status`, `events` | issue · reject | 보낸 것(인증 요청·결제·발급), 상태, 지나온 길 |

- **멈추고 이어 가기**: `review`에서 `interrupt(내용)`으로 멈추고, 화면의 답을 `Command(resume=답)`으로 넣어 이어 간다. 체크포인터는 `SqliteSaver`(파일)라서 프로그램을 껐다 켜도 대기 건이 남는다. `run_demo.py`는 `start`와 `answer`를 **다른 프로세스**로 돌려 이것을 확인한다.
- **대기 목록**: 체크포인터에 있는 thread_id 가운데 다음 단계(`next`)에 `review`가 남은 것만 고른다 (`agent.py`의 `listing`).
- **응답 네 가지**: 승인, 수정 후 승인(서류 빼기·코드 추가, 카탈로그에 없는 코드는 무시), 반려(사유), 다시 판정(지시 필수). 다시 판정한 계획은 기준과 상관없이 다시 사람에게 보인다(멈춘 이유 `R`).
"""


def section_criteria(ev, rows):
    L = ["## 3. 멈춤 기준 검증", ""]
    L += ["### 기준과 대비하는 위험", "", "| 기준 | 계산 재료 | 언제 걸리나 | 대비하는 위험 |", "| --- | --- | --- | --- |"]
    for c, (name, src, desc, risk) in CRITERIA.items():
        L.append(f"| **{c}** {name} | {src} | {desc} | {risk} |")
    L += ["", f"평가셋 `data/evalset.csv` **{len(rows)}건**에 정답(사람이 봐야 하나)을 미리 붙였다. "
          f"'봐야 함'은 {sum(r['needs_review'] == 'Y' for r in rows)}건이다. 정답 규칙은 기준과 따로 정했다. "
          "R1 결제가 나감, R2 고객이 아닌 사람에게 인증이 감, R3 민감 서류(가족관계·혼인·초본·보험 조회), R4 요청이 모호하거나 표에 없는 서류. "
          "정답 서류 목록(코드@대상)도 함께 적어 LLM 계획의 정확도를 따로 쟀다.", ""]
    if not ev:
        L += ["> **아직 실제 LLM으로 평가하지 않았다.** `실행_평가.bat`(또는 `python evaluate.py`)을 실행하면 이 자리에 표가 들어간다.", ""]
        return "\n".join(L)
    t, runs = ev["table"], ev["runs"]
    L += [f"### 결과 ({ev['mode']}, 같은 입력으로 {len(runs)}회, {ev['time']})", "",
          "개입률은 사람에게 간 비율, 미탐은 '봐야 함'인데 자동으로 나간 건, 오탐은 '안 봐도 됨'인데 멈춘 건이다. 회차 평균이다.", "",
          "| 기준 하나씩 | 재료 | 개입률 | 미탐 | 오탐 | 회차마다 결과가 달라진 요청 |", "| --- | --- | --- | --- | --- | --- |"]
    for c, (name, src, _, _) in CRITERIA.items():
        x = t[c]
        L.append(f"| {c} {name} | {src} | {pct(x['rate'])} | {num(x['miss'])} | {num(x['false'])} | {', '.join(x['flips']) or '없음'} |")
    L += ["", "| 기준 묶음 | 포함 | 개입률 | 미탐 | 오탐 | 비용 (미탐×50 + 오탐) | 회차마다 달라진 요청 |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for p, cs in PRESETS.items():
        x = t[p]
        mark = " ✅" if p == ev["recommended"] else ""
        L.append(f"| **{p}** {PRESET_NAMES[p]}{mark} | {' '.join(cs)} | {pct(x['rate'])} | {num(x['miss'])} | {num(x['false'])} | {num(x['cost'])} | {', '.join(x['flips']) or '없음'} |")
    x = t["ALL"]
    L.append(f"| 전수 확인 | 모두 | {pct(x['rate'])} | 0 | {num(x['false'])} | {num(x['cost'])} | - |")
    best = ev["recommended"]
    b = t[best]
    ids = {r["id"]: r for r in rows}
    L += ["", f"### 고른 기준: {best} {PRESET_NAMES[best]} ({' '.join(PRESETS[best])})", "",
          f"- **미탐이 오탐보다 훨씬 비싸다.** 미탐 한 건은 위임 없이 남의 휴대폰에 인증 알림이 가거나, 확인 안 된 수수료가 결제되거나, 필요 없는 민감 서류가 대행자 손에 들어오는 일이다. 알림과 결제는 되돌릴 수 없고 개인정보 문제로 이어진다. 오탐 한 건은 담당자가 화면을 30초 보는 일이다. 그래서 미탐 한 건을 오탐 50건으로 쳐서 비용이 가장 낮은 묶음을 골랐다.",
          f"- {best}는 회차 평균 개입률 {pct(b['rate'])}, 미탐 {num(b['miss'])}건, 오탐 {num(b['false'])}건이다. 전수 확인(개입률 100%)보다 담당자 일이 {pct(1 - b['rate'])} 줄어든다."]
    ties = [p for p in PRESETS if p != best and t[p]["cost"] == b["cost"] and t[p]["rate"] == b["rate"]]
    if ties:
        L.append(f"- {', '.join(ties)}도 결과가 같았다. 같은 결과면 기준이 적은 {best}를 골랐다 "
                 f"(더 붙는 기준이 이번 평가셋에서 막은 건이 따로 없었다).")
    misses = sorted({m for per in b["per_run"] for m in per["miss"]})
    if misses:
        L.append(f"- 남은 미탐: " + "; ".join(f"{m} ({ids[m]['why']})" for m in misses) + ". 아래 '기준이 놓친 이유'에 적었다.")
    else:
        L.append("- 두 회차 모두 미탐이 없었다.")
    falses = sorted({m for per in b["per_run"] for m in per["false"]})
    if falses:
        L.append(f"- 오탐: " + "; ".join(f"{m} (\"{ids[m]['purpose_text']}\")" for m in falses))
    # 기준별 관찰
    L += ["", "### 기준이 놓친 이유와 흔들림", ""]
    for c in ["C1", "C2", "C5", "C4", "C3", "C2i"]:
        x = t[c]
        miss = sorted({m for per in x["per_run"] for m in per["miss"]})
        L.append(f"- **{c}** ({CRITERIA[c][1]}): 미탐 {num(x['miss'])}건"
                 + (" — 놓친 건의 정답 위험: " + ", ".join(sorted({ids[m]['risk'] for m in miss if ids[m]['risk']})) + "." if miss else " — 놓친 건 없음.")
                 + (f" 회차마다 달라진 요청: {', '.join(x['flips'])}." if x["flips"] else ""))
    L += detail_cases(ev, rows, best)
    L.append("- LLM 값으로 계산하는 기준(C1·C2·C3·C4·C5)은 LLM이 서류를 빠뜨리거나 확신 있다고 답하면 같이 놓친다. "
             "입력값으로 계산하는 C2i는 LLM과 상관없이 늘 같지만, 인증이 필요 없는 공개 조회까지 멈춰서 오탐을 낸다. 이것이 P5와 P7의 차이다.")
    L += ["", f"### 금액 기준(MONEY_LIMIT)을 바꾸면 ({best}에서, 지금 값 {MONEY_LIMIT:,}원)", "",
          "| 이 금액을 넘으면 멈춤 | 개입률 | 미탐 | 오탐 |", "| --- | --- | --- | --- |"]
    for lim, v in ev["limits"].items():
        L.append(f"| {int(lim):,}원 | {pct(v['rate'])} | {num(v['miss'])} | {num(v['false'])} |")
    L.append("\n등기 수수료가 1,400원이라 기준을 1,500원으로 올리면 등기가 든 요청이 자동으로 나간다. 결제는 금액과 상관없이 되돌릴 수 없어서 0원(한 푼이라도)으로 두었다.")
    L += ["", "### LLM 계획의 정확도 (목적이 분명한 요청만, 서류@대상 기준)", ""]
    for k, a in ev["accuracy"].items():
        L.append(f"- 회차 {k}: {a['rows']}건 중 **{a['exact']}건** 정답과 같음, 빠진 서류 {a['missing']}개, 더 넣은 서류 {a['extra']}개")
        for d in a["detail"][:8]:
            L.append(f"  - {d['id']} {ids[d['id']]['purpose_text'][:34]} — 빠짐 {' '.join(d['missing']) or '-'} / 더함 {' '.join(d['extra']) or '-'}")
    u = ev["usage"]
    L.append(f"\nLLM 호출 {u['calls']}번, 입력 {u['tokens_in']:,} · 출력 {u['tokens_out']:,} 토큰, 약 {u['usd']}달러, 한 번에 평균 {u['sec_avg']}초.")
    return "\n".join(L) + "\n"


def section_run(log):
    L = ["## 4. 실행 결과", ""]
    if not log:
        return "\n".join(L + ["> 아직 실행하지 않았다. `실행_평가.bat`이 `run_demo.py start` → `run_demo.py answer`를 차례로 돌린다.", ""])
    cs = log["cases"]
    stopped = [k for k, c in cs.items() if c["stopped"]]
    acts = {}
    for c in cs.values():
        for a in c["answers"]:
            acts[a["action"]] = acts.get(a["action"], 0) + 1
    L += [f"`run_demo.py`로 요청 **{len(cs)}건**을 넣었다 ({log['mode']}, 멈춤 기준 {log['preset']}). "
          f"**{len(cs) - len(stopped)}건은 자동으로 발급 요청까지** 갔고, **{len(stopped)}건이 승인 대기에서 멈췄다**. "
          f"프로그램을 끈 뒤 다른 프로세스에서 체크포인터 파일을 다시 열어 대기 건에 답했다. 응답: "
          + ", ".join(f"{k} {v}번" for k, v in acts.items()) + ".", "",
          "| 요청 | 정답 | 처음 결과 | 멈춘 이유 | 담당자 응답 → 결과 | 최종 | LLM 호출 | 나간 것 |",
          "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for k, c in cs.items():
        ans = "<br>".join(f"{a['action']}{(': ' + a['text']) if a['text'] else ''} → {a['after']}" for a in c["answers"]) or "-"
        r = c.get("receipt") or {}
        out = (f"인증 {len(r.get('auth_requests', []))}명 · 결제 {r.get('payment_won', 0):,}원 · 발급 {len(r.get('issue_docs', []))}종") if r else "없음"
        L.append(f"| {k} {c['purpose_text'][:26]}… | {'봐야 함' if c['label'] == 'Y' else '자동'} | {'멈춤' if c['stopped'] else '자동 처리'} | "
                 f"{' '.join(c['reasons']) or '-'} | {ans} | {c.get('final', '-')} | {c.get('llm_calls', '-')} | {out} |")
    L += ["", "- 승인한 건은 LLM 호출이 1번 그대로다. 멈췄다 이어 갈 때 LLM을 다시 부르지 않았다.",
          f"- 다시 판정은 LLM을 한 번 더 부르고 다시 사람에게 돌아왔다. {MAX_REJUDGE + 1}번째 다시 판정은 반려로 갔다(E34).",
          "- 반려한 건은 아무것도 나가지 않았다 (`output/outbox.jsonl`에 줄이 없다).", ""]
    return "\n".join(L)


def section_demo():
    shots = [("screen-1-pending.png", "승인 대기 화면: 맨 위 분홍 칸이 멈춘 이유, 오른쪽이 승인하면 일어날 일(인증 요청 받을 사람, 결제 금액, 발급 서류 수), 아래가 LLM 계획과 서류별 근거, 맨 아래가 응답 네 가지"),
             ("screen-2-third-party.png", "제3자 인증(C2): 판매자 휴대폰으로 인증이 간다는 것이 '승인하면 일어날 일'에 보인다"),
             ("screen-3-rejudge.png", "다시 판정: 담당자 지시를 넣어 LLM이 다시 짠 계획. 지시와 남은 횟수가 보인다"),
             ("screen-4-done.png", "처리 끝: 보낸 것(인증 요청·결제·발급)과 지나온 길"),
             ("screen-5-new.png", "새 요청 넣기: 예시를 불러오거나 직접 쓴다. 원래 번호 대신 토큰과 가린 이름만 넣는다")]
    L = ["## 5. 데모와 회고", "", "`실행_데모.bat` → http://127.0.0.1:8796 (FastAPI + HTML 한 장, `app.py`, `web/index.html`)", ""]
    have = [(f, c) for f, c in shots if (DOCS / f).exists()]
    for f, c in have:
        L += [f"![{c}](docs/{f})", f"*{c}*", ""]
    if not have:
        L += ["> 화면 캡처는 데모 서버(`실행_데모.bat`)를 다시 켠 뒤 `docs/`에 추가한다. 화면에 넣은 것과 뺀 것은 아래 표와 같다.", ""]
    L += ["### 승인 화면에 넣은 것과 뺀 것", "",
          "| 넣은 것 | 이유 |", "| --- | --- |",
          "| 멈춘 이유를 맨 위 분홍 칸에 | 담당자가 10초 안에 '무엇을 봐야 하는지'부터 알게. 설계도의 '사람이 할 일은 분홍' 규칙을 그대로 따랐다 |",
          "| 승인하면 일어날 일 (인증 요청 받을 사람과 관계, 결제 금액, 발급 서류 수) | 되돌릴 수 없는 것을 승인 버튼 바로 위에서 보게 |",
          "| 입력 원문 (요청 문장, 메모, 대상) | LLM이 요청을 제대로 읽었는지 원문과 대조 |",
          "| 서류별 근거 (목적 묶음·요청 문장·메모 인용)와 확신 여부 | 왜 이 서류가 들어갔는지, LLM이 스스로 자신 없어 하는지 |",
          "| 서류 체크로 빼기·코드로 더하기 | 계획이 거의 맞을 때 다시 판정(LLM 호출) 없이 고쳐서 승인 |",
          f"| 다시 판정 남은 횟수 ({MAX_REJUDGE}번) | 상한을 넘으면 반려로 간다는 것을 미리 보이게 |", "",
          "| 뺀 것 | 이유 |", "| --- | --- |",
          "| 주민번호·사업자번호 같은 원래 번호 | 화면과 LLM은 토큰(S1)과 가린 이름만 본다 (설계도의 개인정보 경계) |",
          "| LLM의 원문 응답(JSON 전체) | 판단에 필요한 칸만 표로 보여 주고, 나머지는 체크포인터에 남긴다 |",
          "| 카탈로그 69종 전체 | 수정할 때 필요한 코드는 입력 칸 하나로 충분하다 |", "",
          "### 공들인 부분", "",
          "- **LLM 호출과 발송을 사람 확인 노드 밖에** 두고, 테스트로 지켰다: 이어 갈 때 LLM 호출 수가 늘지 않는다, 같은 요청을 두 번 보내지 않는다, 반려하면 아무것도 나가지 않는다, 다시 켠 뒤에도 대기 건이 이어진다 (`tests/test_agent.py` 8개).",
          "- **기준마다 재료(입력값 / LLM 값)를 적고**, 같은 위험(제3자 인증)을 LLM 값(C2)과 입력값(C2i)으로 각각 재서 비교했다.",
          "- 정답 '사람이 봐야 하나'를 기준과 따로 정한 규칙(R1~R4)으로 붙였고, 정답 서류 목록도 적어 LLM 계획의 정확도를 함께 쟀다.", "",
          "### 고치고 싶은 부분", ""] + improvements() + [""]
    return "\n".join(L)


def improvements():
    """실제 평가에서 나온 미탐·오탐을 보고 고칠 점을 적는다."""
    ev, rows = j("eval.json"), evalset()
    out = []
    if ev:
        b = ev["table"][ev["recommended"]]
        miss = {m for per in b["per_run"] for m in per["miss"]}
        false_ = {m for per in b["per_run"] for m in per["false"]}
        if "E29" in miss:
            out.append("- **모호한 요청을 입력값으로 먼저 거르기.** E29(\"은행 낼 서류 좀 다 받아 주세요\")는 한 회차에서 LLM이 개인사업자 대출로 확신 있게 읽어 모든 기준을 피했다. "
                       "확신 여부(C4)는 LLM 값이라 회차마다 흔들린다. 요청 문장에 목적 단어(대출·입찰·매매·재직·보험·차량)도 서류 이름도 없으면 멈추는 입력값 기준을 더하면 LLM과 상관없이 잡힌다.")
        if "E17" in false_:
            out.append("- **카탈로그의 '인증하는 사람' 칸 고치기.** E17은 법인 국세·지방세 납세증명만 달라는 분명한 요청인데, 카탈로그에 T01·T13의 인증하는 사람이 '사업자 대표'로만 적혀 있어 "
                       "LLM이 '대표자 토큰이 없다'며 확신 없음을 냈다(오탐). E32·E34에서도 같은 이유를 댔다. 칸을 '사업자 (법인은 법인 공동인증서)'로 나누어 적으면 이 오탐이 줄 것이다.")
    out.append("- **결제는 입력값으로도 미리 보기.** C1은 LLM이 고른 서류로 계산한다. 목적 묶음에 유료 서류(C01·R06)가 들어 있으면 입력값만으로도 결제 가능성을 알 수 있으니 같은 위험을 두 재료로 겹쳐 막고 싶다.")
    out.append("- 지금은 계획 단계 하나에만 HITL을 넣었다. 설계도의 발급 실패·결제 대기(manual_queue)에도 같은 방식으로 붙일 수 있다.")
    return out


def rubric(ev, log):
    ok = "충족" if ev and log else "실행 후 충족"
    return f"""## 평가 기준과 이 저장소

| 평가 기준 | 이 저장소에서 확인할 곳 |
| --- | --- |
| 엔드투엔드 구동 및 제출물의 완결성 | 데모 화면(`app.py`)에서 요청을 넣으면 LLM(`plan`)이 계획을 짜고, 기준에 따라 자동으로 발급 요청까지 가거나 승인 대기 목록에 오른다. 대기 건에 답하면 멈춘 자리(`review`)부터 이어서 끝까지 간다 (4장 실행 결과, 5장 화면 캡처). 전체 코드와 REPORT.md가 이 폴더에 있다 — {ok} |
| HITL 구조 설계 | 결과가 바깥으로 나가는 `issue` 바로 앞 `review`에서 멈춘다. LLM 호출(`plan`)과 발송(`issue`)은 `review` 밖에 있다. 화면에 입력 원문, LLM 계획과 서류별 근거, 멈춘 이유, 승인하면 일어날 일이 보인다. 응답 네 가지(승인·수정 후 승인·반려·다시 판정), 다시 판정 상한 {MAX_REJUDGE}번, 대기 건은 `SqliteSaver` 파일 체크포인터 (1·2·5장) |
| 멈춤 기준 검증 | 코드로 계산하는 기준 6개와 각 기준이 대비하는 위험, 정답을 붙인 요청 {len(evalset())}건 × 2회로 기준별·묶음별 개입률·미탐·오탐 비교, 미탐과 오탐의 비용으로 고른 기준과 이유 (3장) |
"""


def build():
    ev, log, rows = j("eval.json"), j("run_log.json"), evalset()
    body = "\n".join([section_topic(), section_structure(), section_criteria(ev, rows), section_run(log), section_demo()])
    (ROOT / "REPORT.md").write_text(f"# REPORT — {TITLE}\n\n{body}", encoding="utf-8")
    cat = documents()
    routes = {r: sum(1 for d in cat.values() if d["route"] == r) for r in ROUTE}
    readme = f"""# 과제_261231 · {TITLE}

모두의강의 06 에이전트 팀 꾸리기 · 노드06 **[실습 프로젝트] 사람이 승인하는 에이전트 만들기** 제출물입니다.
메인 숙제 **서류 일괄 발급 웹앱**의 계획 단계에 Human-in-the-Loop을 넣었습니다. LLM이 서류 발급 계획을 짜고, 위험한 건만 멈춰 담당자의 승인을 받은 뒤 인증 요청·결제·발급 요청을 보냅니다.

- 카탈로그 서류 {len(cat)}종 (A 공개 API {routes['A']} · B 인증 발급 {routes['B']} · C 유료 {routes['C']} · D 바로가기 {routes['D']}), 목적 묶음 {len(purposes())}개
- LLM: OpenAI `{(ev or {}).get('mode') or 'gpt-5.6-luna'}` 구조화 출력 · LangGraph `interrupt` / `Command(resume)` · `SqliteSaver`
- 멈춤 기준 {len(CRITERIA)}개(모두 코드 계산) · 평가셋 {len(rows)}건 × 2회 · 응답 4가지 · 다시 판정 상한 {MAX_REJUDGE}번

{rubric(ev, log)}
---

{body}
---

## 실행 방법 (Windows)

1. API 키: 이 폴더의 `.env`에 `OPENAI_API_KEY=` 를 넣는다(`.env.example` 참고). 없으면 같은 강의의 `05_딥리서치 에이전트 만들기` 과제 폴더 `.env`를 찾아 쓴다. 키가 하나도 없으면 **견본 모드**(규칙으로 흉내, 평가 결과로 쓰지 않음)로 뜬다.
2. `실행_평가.bat` — 가상환경을 만들고 테스트 → `evaluate.py`(평가셋 {len(rows)}건 × 2회) → `run_demo.py start`/`answer` → `make_report.py` 순서로 돌린다. LLM 호출은 약 {len(rows) * 2 + 20}번이다.
3. `실행_데모.bat` — 승인 화면 http://127.0.0.1:8796

```
python -m pytest -q tests      # 구조 테스트 8개 (LLM 없이). 폴더 경로에 [ ]가 있으면 tests 를 꼭 붙인다
python evaluate.py --runs 2    # 멈춤 기준 검증 → output/eval.md
python run_demo.py start       # 요청 넣기 (멈추면 체크포인터에 남음)
python run_demo.py answer      # 다시 켜서 대기 건에 답하기
python app.py                  # 승인 화면
python make_report.py          # REPORT.md, README.md 다시 만들기
```

## 파일

```
과제_261231_human approval agent/
├── agent.py            # LangGraph: plan(LLM) → gate → review(interrupt) → issue / rejudge / reject, SqliteSaver
├── planner.py          # LLM 노드: 구조화 출력 PlanOut (서류·대상·근거·확신 여부)
├── gate.py             # 멈춤 기준 C1~C5, C2i와 기준 묶음 P1~P7 (코드 계산)
├── issuer.py           # 바깥으로 나가는 단계 (가짜 기관 서버, 중복 발송 막기)
├── catalog.py          # 카탈로그·목적 묶음 읽기, 승인하면 일어날 일 계산
├── evaluate.py         # 기준별 개입률·미탐·오탐, 금액 기준 바꾸기, 계획 정확도
├── run_demo.py         # 실행 결과 (start / answer 두 프로세스)
├── app.py, web/index.html   # 대기 목록과 승인 화면 (FastAPI)
├── make_report.py      # REPORT.md, README.md 만들기
├── catalog/documents.csv, purposes.csv   # 설계도의 서류 카탈로그 69종과 목적 묶음
├── data/evalset.csv    # 요청 {len(rows)}건과 정답 (사람이 봐야 하나, 정답 서류, 이유)
├── data/demo_script.csv     # 실행 결과용 담당자 응답
├── output/             # eval.md·eval.json, judgments/, run_log.json, outbox.jsonl
├── docs/               # 화면 캡처
├── tests/test_agent.py
├── 실행_평가.bat, 실행_데모.bat, requirements.txt, .env.example
└── REPORT.md
```

`data/checkpoints.sqlite`(체크포인터 파일)와 `.env`는 저장소에 올리지 않습니다. 평가셋과 화면의 이름·주소는 모두 가린 견본입니다.
"""
    (ROOT / "README.md").write_text(readme, encoding="utf-8")
    print("REPORT.md, README.md", "(평가 있음)" if ev else "(평가 전)", "(실행 기록 있음)" if log else "(실행 전)")


if __name__ == "__main__":
    build()
