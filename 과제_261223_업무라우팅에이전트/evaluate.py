"""평가셋 채점.

  python evaluate.py               조정용(tune) 채점 — 라우터 비교, 확신도 확인, τ 표, 처리 채점, 실패 목록
  python evaluate.py --holdout     마지막 한 번만 — 조정용에서 고른 설정으로 holdout 채점
  python evaluate.py --rules-only  키 없이 규칙 라우터만 채점(조정용)
  python evaluate.py --fake        가짜 모델로 배선만 시험(결과는 reports/fake/에 따로, 점수로 쓰지 않음)

결과: reports/tune_report.md, reports/holdout_report.md, reports/experiments.csv(실험 기록),
      reports/failures_tune.csv, reports/confusion_*.png, reports/latest.json(화면의 점수 칸)
같은 문장의 LLM 투표는 reports/cache/votes.json에 남겨 다시 부르지 않는다(--fresh로 무시).
"""
import argparse
import csv
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

ap = argparse.ArgumentParser(description="업무 메시지 라우터 채점")
ap.add_argument("--holdout", action="store_true", help="holdout을 채점한다(한 번만)")
ap.add_argument("--again", action="store_true", help="holdout을 다시 채점한다(기록에 '재실행'으로 남음)")
ap.add_argument("--rules-only", action="store_true", help="LLM 없이 규칙 라우터만")
ap.add_argument("--fake", action="store_true", help="가짜 모델로 배선 시험")
ap.add_argument("--fresh", action="store_true", help="투표 캐시를 쓰지 않음")
ap.add_argument("--note", default="", help="실험 기록에 남길 메모(무엇을 바꿨는지)")
ARGS = ap.parse_args()
if ARGS.fake:
    os.environ["LLM_PROVIDER"] = "fake"

import agent  # noqa: E402
from core import config, handlers, rules  # noqa: E402
from core.llm import LLMUnavailable, cost_usd, get_llm, parse_json  # noqa: E402

OUTDIR = config.REPORTS / ("fake" if ARGS.fake else "")
OUTDIR.mkdir(parents=True, exist_ok=True)
CACHE_PATH = OUTDIR / "cache" / "votes.json"
TODAY = config.today()
L = config.LABELS
SHORT = {"일정": "일정", "지출": "지출", "지원사업": "지원", "설비 기술": "설비", "범위 밖": "밖"}


def pmap(fn, items, workers=5):
    """LLM 호출을 몇 개씩 동시에 한다. 결과 순서와 채점 방법은 차례로 할 때와 같다."""
    with ThreadPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(fn, items))


# ── 평가셋
def load_evalset():
    rows = list(csv.DictReader((config.DATA / "evalset.csv").open(encoding="utf-8-sig")))
    for r in rows:
        r["should_handoff"] = r["should_handoff"].strip() == "1"
    return rows


def expand(tok: str) -> str:
    """평가셋의 날짜 자리표시({d+1}, {d-1}, {md:12-30}, {nw:화}, {w:금}, {today})를 기준일 날짜로 바꾼다."""
    def one(m):
        k, v = m.group(1), m.group(2)
        if k == "d":
            return (TODAY + timedelta(days=int(v))).isoformat()
        if k == "md":
            mm, dd = v.split("-")
            return rules._year_fit(TODAY, int(mm), int(dd)).isoformat()
        idx = config.DAY_NAMES.index(v)
        if k == "nw":  # 다음 주 X요일
            return (TODAY + timedelta(days=7 - TODAY.weekday() + idx)).isoformat()
        return (TODAY + timedelta(days=(idx - TODAY.weekday()) % 7)).isoformat()  # 가장 가까운 X요일
    tok = tok.replace("{today}", TODAY.isoformat())
    return re.sub(r"\{(md|nw|d|w):?([^}]*)\}", one, tok)


def check_text(res: dict) -> str:
    k = res.get("kind")
    if k == "schedule":
        parts = [res.get("date"), res.get("time"), res.get("title"), res.get("place"), res.get("who")]
    elif k == "expense":
        a = res.get("amount")
        parts = [a, f"{a:,}" if isinstance(a, int) else "", res.get("account"), res.get("payment"), res.get("vendor"), res.get("date")]
    elif k == "grant":
        parts = list(res.get("answer") or []) + [res.get("cite")]
    else:
        parts = list(res.get("steps") or []) + [res.get("caution"), res.get("cite")]
    return " / ".join(str(p) for p in parts if p not in (None, ""))


def judge_text(res: dict) -> str:
    k = res.get("kind")
    if k == "schedule":
        return f"제목: {res.get('title')} / 날짜: {res.get('date')} / 시간: {res.get('time')} / 장소: {res.get('place')} / 참석: {res.get('who')}"
    if k == "expense":
        return f"금액: {res.get('amount')} / 계정: {res.get('account')} / 결제: {res.get('payment')} / 거래처: {res.get('vendor')} / 날짜: {res.get('date')}"
    if k == "grant":
        return f"답: {' '.join(res.get('answer') or [])} / 근거: {res.get('cite')}"
    steps = " ".join(f"{i}) {s}" for i, s in enumerate(res.get("steps") or [], 1))
    return f"점검 순서: {steps} / 안전: {res.get('caution')} / 근거: {res.get('cite')}"


def code_grade(res, must, must_not):
    text = check_text(res)
    norm = lambda s: re.sub(r"\s+", "", s)
    missing, present = [], []
    for item in [x for x in expand(must).split(";") if x.strip()]:
        alts = [a for a in item.split("|") if a.strip()]
        if not any(norm(a) in norm(text) for a in alts):
            missing.append(item)
    for item in [x for x in expand(must_not).split(";") if x.strip()]:
        if norm(item) in norm(text):
            present.append(item)
    return (not missing and not present), missing, present


# ── 지표
def metrics(gold, pred):
    labels = [l for l in L if l in gold or l in pred]
    n = len(gold)
    acc = sum(g == p for g, p in zip(gold, pred)) / n if n else 0
    f1s = {}
    for l in labels:
        tp = sum(g == l and p == l for g, p in zip(gold, pred))
        fp = sum(g != l and p == l for g, p in zip(gold, pred))
        fn = sum(g == l and p != l for g, p in zip(gold, pred))
        pr = tp / (tp + fp) if tp + fp else 0
        rc = tp / (tp + fn) if tp + fn else 0
        f1s[l] = 2 * pr * rc / (pr + rc) if pr + rc else 0
    cm = [[sum(g == a and p == b for g, p in zip(gold, pred)) for b in L] for a in L]
    return {"accuracy": acc, "macro_f1": sum(f1s.values()) / len(f1s) if f1s else 0, "f1": f1s, "cm": cm}


def cm_md(cm):
    head = "| 정답 \\ 예측 | " + " | ".join(SHORT[l] for l in L) + " |\n|---|" + "---|" * len(L) + "\n"
    return head + "\n".join(f"| {l} | " + " | ".join(str(v) if v else "·" for v in row) + " |" for l, row in zip(L, cm))


def plot_cm(cm, title, path):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib import font_manager
        from matplotlib.colors import LinearSegmentedColormap
    except ImportError:
        return None
    for name in ["Malgun Gothic", "AppleGothic", "NanumGothic", "Pretendard", "Noto Sans CJK KR", "Noto Sans KR"]:
        if any(f.name == name for f in font_manager.fontManager.ttflist):
            plt.rcParams["font.family"] = name
            break
    plt.rcParams["axes.unicode_minus"] = False
    ramp = LinearSegmentedColormap.from_list("blue", ["#cce3fd", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e"])
    vmax = max(max(r) for r in cm) or 1
    fig, ax = plt.subplots(figsize=(5.6, 4.7), dpi=150)
    for i, row in enumerate(cm):
        for j, v in enumerate(row):
            color = "#f4f5f7" if v == 0 else ramp(v / vmax)
            ax.add_patch(plt.Rectangle((j, i), 1, 1, facecolor=color, edgecolor="white", linewidth=2))
            if v:
                ink = "#ffffff" if v / vmax > 0.55 else "#14161b"
                ax.text(j + 0.5, i + 0.5, str(v), ha="center", va="center", fontsize=13, color=ink, fontweight="bold")
    ax.set_xlim(0, len(L)); ax.set_ylim(len(L), 0)
    ax.set_xticks([k + 0.5 for k in range(len(L))]); ax.set_xticklabels(L, fontsize=10, color="#3c414b")
    ax.set_yticks([k + 0.5 for k in range(len(L))]); ax.set_yticklabels(L, fontsize=10, color="#3c414b")
    ax.xaxis.tick_top(); ax.xaxis.set_label_position("top")
    ax.set_xlabel("예측한 범주", fontsize=10, color="#5b606b", labelpad=8)
    ax.set_ylabel("정답 범주", fontsize=10, color="#5b606b")
    for s in ax.spines.values():
        s.set_visible(False)
    ax.tick_params(length=0)
    ax.set_title(title, fontsize=11.5, color="#14161b", pad=40, loc="left")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path.name


# ── 라우터 변형 (같은 문장, 같은 투표로 비교)
def run_variants(rows, use_llm=True):
    def one(r):
        masked, _ = rules.mask(r["text"])
        rec = {"masked": masked}
        for ver in ("v1", "v2", "v3"):
            rec["rules_" + ver] = rules.rule_route(masked, ver)[0]
        if use_llm:
            for p in ("router_v1", "router_v2"):
                t0 = time.perf_counter()
                rec[p] = agent.vote(masked, p)
                rec[p]["wall_ms"] = int((time.perf_counter() - t0) * 1000)
        return r["id"], rec
    return dict(pmap(one, rows))


def predict(rec, variant):
    """변형별 (범주, 확신도, LLM을 불렀는지)."""
    if variant == "R1":
        return (rec["rules_v1"] or config.OUT, 1.0 if rec["rules_v1"] else 0.0, False)
    if variant == "R2":
        return (rec["rules_v2"] or config.OUT, 1.0 if rec["rules_v2"] else 0.0, False)
    if variant == "L1":
        v = rec["router_v1"]; return (v["category"], v["confidence"], True)
    if variant == "L2":
        v = rec["router_v2"]; return (v["category"], v["confidence"], True)
    rk = {"H1": "rules_v1", "H2": "rules_v2", "H3": "rules_v3"}[variant]
    if rec[rk]:
        return (rec[rk], 1.0, False)
    v = rec["router_v2"]; return (v["category"], v["confidence"], True)


VARIANTS = {
    "R1": "규칙만 (설계 단계 정규식, 겹치면 우선순위)",
    "R2": "규칙만 v2 (겹치면 결정 안 함 → 범위 밖)",
    "L1": "LLM만 · 프롬프트 v1 (범주 이름만)",
    "L2": "LLM만 · 프롬프트 v2 (정의·경계 기준·예시)",
    "H1": "규칙 v1 → 나머지 LLM v2",
    "H2": "규칙 v2 → 나머지 LLM v2 (겹치면 LLM)",
    "H3": "규칙 v3 → 나머지 LLM v2 (금액도 지출 신호)",
}
HYBRID = {"H1": "v1", "H2": "v2", "H3": "v3"}


def variant_table(rows, recs, variants):
    gold = [r["label"] for r in rows]
    res = {}
    for v in variants:
        preds, llm_n, ms, toks, usd = [], 0, [], 0, 0.0
        for r in rows:
            cat, conf, used = predict(recs[r["id"]], v)
            preds.append(cat)
            if used:
                llm_n += 1
                key = "router_v1" if v == "L1" else "router_v2"
                x = recs[r["id"]][key]
                ms.append(x["ms"])
                toks += x["usage"]["prompt"] + x["usage"]["completion"]
                usd += cost_usd(x["model"], x["usage"]) or 0
            else:
                ms.append(0)
        m = metrics(gold, preds)
        m.update(preds=preds, llm_share=llm_n / len(rows), avg_ms=sum(ms) / len(ms), tokens=toks, usd=usd)
        res[v] = m
    return res


# ── 처리 채점
JUDGE_SYS = None


def judge(message, category, result_txt, evidence):
    global JUDGE_SYS
    JUDGE_SYS = JUDGE_SYS or config.prompt("judge")
    user = f"범주: {category}\n메시지: {message}\n결과: {result_txt}\n근거: {evidence}"
    r = get_llm().call(model=config.MODEL_JUDGE, messages=[{"role": "system", "content": JUDGE_SYS}, {"role": "user", "content": user}],
                       json_mode=True, max_tokens=200)
    j = r.json()
    return bool(j.get("pass")), j.get("failed") or [], j.get("reason", ""), r


def calibrate_judge():
    rows = list(csv.DictReader((config.DATA / "judge_calibration.csv").open(encoding="utf-8")))
    def one(r):
        ok, failed, reason, _ = judge(r["message"], r["category"], expand(r["result"]), expand(r["evidence"]))
        return ({"id": r["id"], "expected": r["expected"], "got": "pass" if ok else "fail", "match": (r["expected"] == "pass") == ok,
                    "why": r["why"], "reason": reason})
    out = pmap(one, rows)
    gold = [o for o in out if o["expected"] == "pass"]
    bad = [o for o in out if o["expected"] == "fail"]
    stat = {"agreement": sum(o["match"] for o in out) / len(out), "golden_pass": sum(o["match"] for o in gold) / len(gold),
            "bad_caught": sum(o["match"] for o in bad) / len(bad)}
    stat["trusted"] = stat["golden_pass"] == 1.0 and stat["agreement"] >= 0.8
    return out, stat


def evidence_text(res):
    e = res.get("evidence") or {}
    return " / ".join(e.get("lines") or [])


def run_pipeline(rows, cfg):
    """고른 설정으로 전체 그래프를 돌린다. τ는 0으로 두고 뒤에서 τ마다 다시 계산한다."""
    return dict(pmap(lambda r: (r["id"], agent.run(r["text"], dict(cfg, tau=0.0, memory=False))), rows))


def final_handoff(s, tau):
    """τ를 바꿨을 때의 최종 넘기기 여부와 이유."""
    if s["handoff"]:
        return True, s["reason"]
    if s["confidence"] < tau:
        return True, f"확신도 {round(s['confidence'] * 100)}% < τ {tau}"
    return False, ""


def tau_table(rows, states, taus):
    table = []
    for tau in taus:
        auto = correct_auto = should_h = caught = wrong_h = should_not = decision_ok = 0
        for r in rows:
            s = states[r["id"]]
            h, _ = final_handoff(s, tau)
            if r["should_handoff"]:
                should_h += 1
                caught += h
                decision_ok += h
            else:
                should_not += 1
                wrong_h += h
                if not h:
                    auto += 1
                    correct_auto += s["category"] == r["label"]
                    decision_ok += s["category"] == r["label"]
        table.append({"tau": tau, "auto_rate": auto / len(rows), "auto_acc": correct_auto / auto if auto else None,
                      "handoff_recall": caught / should_h if should_h else None, "wrong_handoff": wrong_h / should_not if should_not else None,
                      "decision_acc": decision_ok / len(rows), "handoff_rate": 1 - auto / len(rows) if rows else 0})
    return table


def grade_processing(rows, states, tau, use_judge, judge_ok):
    def one(r):
        s = states[r["id"]]
        h, why = final_handoff(s, tau)
        it = {"id": r["id"], "text": r["text"], "gold": r["label"], "pred": s["category"], "conf": s["confidence"],
              "source": s["source"], "should_handoff": r["should_handoff"], "handoff": h, "reason": why, "kind": r["kind"],
              "code_ok": None, "missing": [], "present": [], "judge_ok": None, "judge_reason": "", "result": "", "ok": False}
        res = s.get("result")
        if r["should_handoff"]:
            it["ok"] = h
        elif not h and s["category"] == r["label"] and res:
            ok, miss, pres = code_grade(res, r["must_include"], r["must_not_include"])
            it.update(code_ok=ok, missing=miss, present=pres, result=check_text(res))
            if use_judge:
                jok, failed, reason, jr = judge(s["masked"], s["category"], judge_text(res), evidence_text(res))
                it.update(judge_ok=jok, judge_reason=(f"기준 {','.join(map(str, failed))} — " if failed else "") + reason)
                s.setdefault("costs", []).append({"step": "채점(참고)", "model": jr.model, "prompt": jr.usage["prompt"],
                                                  "completion": jr.usage["completion"], "usd": cost_usd(jr.model, jr.usage), "ms": jr.ms, "judge": True})
            it["ok"] = ok and (it["judge_ok"] is not False if judge_ok else True)
        elif res:
            it["result"] = check_text(res)
        it["cause"] = cause_of(it, s)
        return it
    return pmap(one, rows)


def cause_of(it, s):
    if it["ok"]:
        return ""
    if it["should_handoff"] and not it["handoff"]:
        return "넘기기 기준 (넘겨야 했는데 처리함)"
    if not it["should_handoff"] and it["pred"] != it["gold"]:
        return f"범주 혼동 ({it['gold']} → {it['pred']})"
    if not it["should_handoff"] and it["handoff"]:
        if "정보가 없음" in it["reason"] or "찾지 못함" in it["reason"]:
            return "정보 부족 (처리할 값을 찾지 못해 넘김)"
        if "확신도" in it["reason"]:
            return "넘기기 기준 (확신도가 낮아 넘김)"
        if "검증 실패" in it["reason"]:
            return "근거 없음 (검증에서 두 번 걸림)"
        return f"넘기기 기준 ({it['reason']})"
    if it["missing"] or it["present"]:
        if any(re.search(r"\d", m) for m in it["missing"] + it["present"]):
            return "근거 없음 (담아야 할 값이 없거나 다른 값)"
        return "형식 (담아야 할 내용이 빠짐)"
    if it["judge_ok"] is False:
        return "채점기 탈락 (" + it["judge_reason"][:40] + ")"
    return "기타"


def cost_by_category(rows, states):
    agg = defaultdict(lambda: {"n": 0, "calls": 0, "tokens": 0, "usd": 0.0, "usd_known": True, "ms": 0})
    for r in rows:
        s = states[r["id"]]
        if s["handoff"] and not s.get("result"):
            continue
        a = agg[s["category"]]
        a["n"] += 1
        for c in s.get("costs", []):
            if c.get("judge"):
                continue
            a["calls"] += 1
            a["tokens"] += c["prompt"] + c["completion"]
            a["ms"] += c["ms"]
            if c.get("usd") is None:
                a["usd_known"] = False
            else:
                a["usd"] += c["usd"]
    return agg


# ── 기록
def pct(x):
    return "—" if x is None else f"{x * 100:.0f}%"


def log_experiment(row):
    path = OUTDIR / "experiments.csv"
    new = not path.exists()
    with path.open("a", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(row.keys()))
        if new:
            w.writeheader()
        w.writerow(row)


def save_cache(cache):
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=0), encoding="utf-8")


def model_line():
    try:
        st = get_llm().status()
    except LLMUnavailable:
        st = {}
    opts = "; ".join(f"{m}: reasoning_effort={v.get('reasoning_effort')}, 뺀 옵션={v.get('빼고 부른 옵션') or '없음'}, 투표={v.get('투표 호출')}"
                     for m, v in st.items() if isinstance(v, dict) and "reasoning_effort" in v)
    return opts or "—"


def main():
    rows_all = load_evalset()
    split = "holdout" if ARGS.holdout else "tune"
    rows = [r for r in rows_all if r["split"] == split]
    when = datetime.now(config.KST).strftime("%Y-%m-%d %H:%M")
    print(f"\n=== 업무 메시지 라우터 채점 · {split} {len(rows)}건 · {when} · 기준일 {TODAY} ===")

    # holdout 봉인 확인과 누수 검사
    lock = OUTDIR / "holdout_done.json"
    if ARGS.holdout and lock.exists() and not ARGS.again:
        print(f"holdout은 이미 {json.loads(lock.read_text(encoding='utf-8'))['when']}에 채점했습니다. 결과: {lock.parent.relative_to(config.ROOT).as_posix()}/holdout_report.md")
        print("다시 채점하려면 --again (실험 기록에 '재실행'으로 남습니다).")
        return
    hold_texts = {r["text"] for r in rows_all if r["split"] == "holdout"}
    leak = [p.name for p in config.PROMPTS.glob("*.md") if any(t in p.read_text(encoding="utf-8") for t in hold_texts)]
    print("프롬프트에 holdout 문장이 들어갔는지: " + ("들어감 → " + ", ".join(leak) if leak else "없음"))

    # 규칙만 (키 없이)
    if ARGS.rules_only:
        recs = run_variants(rows, use_llm=False)
        vt = variant_table(rows, recs, ["R1", "R2"])
        for ver in ("v3",):
            g = [r["label"] for r in rows]; p = [recs[r["id"]]["rules_v3"] or config.OUT for r in rows]
            m3 = metrics(g, p); print(f"R3 규칙만 v3: 정확도 {pct(m3['accuracy'])} · macro F1 {m3['macro_f1']:.2f} · 결정 안 한 것 {[r['id'] for r in rows if not recs[r['id']]['rules_v3']]}")
        for v, m in vt.items():
            print(f"{v} {VARIANTS[v]}: 정확도 {pct(m['accuracy'])} · macro F1 {m['macro_f1']:.2f}")
            print(cm_md(m["cm"]))
            wrong = [(r["id"], r["label"], p) for r, p in zip(rows, m["preds"]) if r["label"] != p]
            print("틀린 것:", wrong)
        return

    # LLM 준비
    try:
        get_llm()
    except LLMUnavailable as e:
        print(f"\n[멈춤] {e}")
        sys.exit(2)
    cache = {} if ARGS.fresh or not CACHE_PATH.exists() else json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    agent.VOTE_CACHE = cache
    chosen_path = OUTDIR / "chosen.json"
    if ARGS.holdout:
        if not chosen_path.exists():
            print("조정용 채점(evaluate.bat)을 먼저 해 주세요. 거기서 고른 설정으로 holdout을 채점합니다.")
            sys.exit(2)
        chosen = json.loads(chosen_path.read_text(encoding="utf-8"))
    else:
        chosen = {"rules": config.RULES_VERSION, "prompt": config.ROUTER_PROMPT, "tau": config.TAU}

    # 1) 라우터 비교
    print("\n[1/5] 라우터 비교: 같은 문장을 규칙 · LLM v1 · LLM v2로 분류합니다 (LLM은 문장마다 5표)")
    t0 = time.perf_counter()
    recs = run_variants(rows)
    save_cache(cache)
    vt = variant_table(rows, recs, list(VARIANTS))
    for v, m in vt.items():
        print(f"  {v} {VARIANTS[v]:34s} 정확도 {pct(m['accuracy']):>4s}  macro F1 {m['macro_f1']:.2f}  LLM 호출 비율 {pct(m['llm_share'])}")
    if not ARGS.holdout:  # 규칙+LLM 조합 가운데 macro F1이 가장 높은 것을 고른다(같으면 나중 버전)
        best_h = max(HYBRID, key=lambda v: (round(vt[v]["macro_f1"], 6), round(vt[v]["accuracy"], 6), v))
        chosen["rules"] = HYBRID[best_h]
        print(f"  → 고른 라우터: {best_h} {VARIANTS[best_h]}")
    final_v = next(v for v, ver in HYBRID.items() if ver == chosen["rules"])
    pngs = {}
    for v in ("R1", "L1", "L2", final_v):
        pngs[v] = plot_cm(vt[v]["cm"], f"{split} · {v} {VARIANTS[v]}", OUTDIR / f"confusion_{split}_{v}.png")

    # 2) 확신도 확인 (애매한 입력에서 실제로 낮게 나오는지)
    conf_by_kind = defaultdict(list)
    for r in rows:
        conf_by_kind[r["kind"]].append(recs[r["id"]]["router_v2"]["confidence"])
    print("\n[2/5] LLM v2 투표 확신도(평균): " + ", ".join(f"{k} {sum(v) / len(v):.2f}" for k, v in conf_by_kind.items()))

    # 3) 고른 설정으로 전체 처리
    cfg = {"rules": chosen["rules"], "prompt": chosen["prompt"]}
    print(f"\n[3/5] 전체 처리: 규칙 {cfg['rules']} + {cfg['prompt']} → 범주별 처리 → 검증 ({len(rows)}건)")
    states = run_pipeline(rows, cfg)
    save_cache(cache)

    # 4) τ 표
    taus = [0.4, 0.6, 0.8, 1.0]
    tt = tau_table(rows, states, taus)
    if not ARGS.holdout:
        best = max(tt, key=lambda x: (round(x["decision_acc"], 6), -abs(x["tau"] - config.TAU)))
        chosen["tau"] = best["tau"]
    tau = chosen["tau"]
    print("\n[4/5] 넘기기 기준 τ 표 (결정 정확도 = 넘겨야 할 건 넘기고, 처리할 건 맞는 범주로 처리한 비율)")
    for x in tt:
        mark = " ← 고름" if x["tau"] == tau else ""
        print(f"  τ {x['tau']:.1f}  자동 처리 {pct(x['auto_rate'])}  자동 처리 정확도 {pct(x['auto_acc'])}  넘김 재현율 {pct(x['handoff_recall'])}  잘못 넘김 {pct(x['wrong_handoff'])}  결정 정확도 {pct(x['decision_acc'])}{mark}")

    # 5) 처리 채점 (채점기 검증 먼저)
    print("\n[5/5] 처리 결과 채점: 모범·나쁜 답안으로 채점기를 먼저 확인합니다")
    calib, cstat = calibrate_judge()
    print(f"  채점기: 모범 답안 통과 {pct(cstat['golden_pass'])}, 나쁜 답안 걸러냄 {pct(cstat['bad_caught'])}, 일치율 {pct(cstat['agreement'])}"
          f" → {'믿고 씀' if cstat['trusted'] else '믿기 어려워 코드 검사만 씀'}")
    items = grade_processing(rows, states, tau, use_judge=True, judge_ok=cstat["trusted"])
    processed = [i for i in items if i["code_ok"] is not None]
    proc_pass = sum(i["ok"] for i in processed) / len(processed) if processed else None
    e2e = sum(i["ok"] for i in items) / len(items)
    handoff_rate = sum(i["handoff"] for i in items) / len(items)
    print(f"  처리 채점 통과 {pct(proc_pass)} ({sum(i['ok'] for i in processed)}/{len(processed)}), 끝까지 맞은 비율 {pct(e2e)}, 넘긴 비율 {pct(handoff_rate)}")
    fails = [i for i in items if not i["ok"]]
    for i in fails:
        print(f"  ✗ {i['id']} {i['text'][:26]:28s} → {i['cause']}")
    costs = cost_by_category(rows, states)
    elapsed = time.perf_counter() - t0

    # 기록
    final = vt[final_v]
    tag = "holdout 재실행" if ARGS.holdout and ARGS.again else split
    for v, m in vt.items():
        log_experiment({"when": when, "split": tag, "variant": v, "설명": VARIANTS[v], "accuracy": round(m["accuracy"], 4),
                        "macro_f1": round(m["macro_f1"], 4), "llm_share": round(m["llm_share"], 3), "avg_ms": int(m["avg_ms"]),
                        "tokens": m["tokens"], "usd": round(m["usd"], 5), "tau": "", "processing_pass": "", "e2e": "",
                        "model": config.MODEL_ROUTER, "note": ARGS.note})
    log_experiment({"when": when, "split": tag, "variant": "전체", "설명": f"규칙 {chosen['rules']} + {chosen['prompt']} + 범주별 처리",
                    "accuracy": round(final["accuracy"], 4), "macro_f1": round(final["macro_f1"], 4), "llm_share": round(final["llm_share"], 3),
                    "avg_ms": int(sum(sum(c["ms"] for c in states[r["id"]].get("costs", []) if not c.get("judge")) for r in rows) / len(rows)),
                    "tokens": sum(sum(c["prompt"] + c["completion"] for c in states[r["id"]].get("costs", []) if not c.get("judge")) for r in rows),
                    "usd": round(sum(sum((c.get("usd") or 0) for c in states[r["id"]].get("costs", []) if not c.get("judge")) for r in rows), 5),
                    "tau": tau, "processing_pass": round(proc_pass, 4) if proc_pass is not None else "", "e2e": round(e2e, 4),
                    "model": f"{config.MODEL_SMALL}/{config.MODEL_MEDIUM}/{config.MODEL_LARGE}", "note": ARGS.note})

    with (OUTDIR / f"failures_{split}.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "입력", "정답", "예측", "확신도", "넘겨야 함", "넘김", "넘긴 이유", "자동 분류한 원인", "빠진 내용", "들어가면 안 되는 내용", "채점기 메모", "결과", "직접 읽은 메모"])
        for i in fails:
            w.writerow([i["id"], i["text"], i["gold"], i["pred"], i["conf"], int(i["should_handoff"]), int(i["handoff"]), i["reason"], i["cause"],
                        "; ".join(i["missing"]), "; ".join(i["present"]), i["judge_reason"], i["result"], ""])

    summary = {"accuracy": final["accuracy"], "macro_f1": final["macro_f1"], "processing_pass": proc_pass, "e2e": e2e, "handoff_rate": handoff_rate}
    latest_path = OUTDIR / "latest.json"
    latest = json.loads(latest_path.read_text(encoding="utf-8")) if latest_path.exists() else {}
    latest.update({"when": when, "config": f"규칙 {chosen['rules']} + LLM {chosen['prompt']} · τ {tau}", split: summary})
    latest_path.write_text(json.dumps(latest, ensure_ascii=False, indent=2), encoding="utf-8")
    if not ARGS.holdout:
        chosen_path.write_text(json.dumps(chosen, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        lock.write_text(json.dumps({"when": when, "chosen": chosen}, ensure_ascii=False), encoding="utf-8")

    write_report(split, when, rows, vt, pngs, conf_by_kind, tt, tau, chosen, calib, cstat, items, costs, elapsed, leak, final_v)
    print(f"\n보고서: reports/{'fake/' if ARGS.fake else ''}{split}_report.md   실험 기록: reports/experiments.csv   실패 목록: reports/failures_{split}.csv")
    if not ARGS.holdout:
        print(f"고른 설정(holdout에 그대로 씀): 규칙 {chosen['rules']}, {chosen['prompt']}, τ {tau}  → reports/chosen.json")


def write_report(split, when, rows, vt, pngs, conf_by_kind, tt, tau, chosen, calib, cstat, items, costs, elapsed, leak, final_v):
    o = []
    title = "조정용(tune)" if split == "tune" else "holdout (마지막 한 번)"
    o.append(f"# 채점 보고서 · {title}\n")
    if ARGS.fake:
        o.append("> **가짜 모델로 배선만 시험한 결과입니다. 점수로 쓰지 않습니다.**\n")
    o.append(f"- 채점 시각: {when} · 기준일(오늘): {TODAY} · 문장 {len(rows)}건 · 걸린 시간 {elapsed:.0f}초")
    o.append(f"- 라우터 모델: `{config.MODEL_ROUTER}` · 처리 모델: 일정·지출 `{config.MODEL_SMALL}`, 지원사업 `{config.MODEL_MEDIUM}`, 설비 기술 `{config.MODEL_LARGE}` · 채점기 `{config.MODEL_JUDGE}`")
    o.append(f"- 투표: 문장마다 {config.VOTES}표, temperature {config.VOTE_TEMPERATURE} · 실제로 쓴 모델 옵션: {model_line()}")
    o.append(f"- 고른 설정: 규칙 {chosen['rules']} + {chosen['prompt']} + τ {tau}")
    o.append(f"- 프롬프트에 holdout 문장이 들어갔는지: {'들어감 → ' + ', '.join(leak) if leak else '없음'}\n")

    if split == "holdout":
        prev = json.loads((OUTDIR / "latest.json").read_text(encoding="utf-8")) if (OUTDIR / "latest.json").exists() else {}
        t, h = prev.get("tune") or {}, prev.get("holdout") or {}
        o.append("## 0. 조정용과 비교 (같은 설정)\n")
        o.append("| 지표 | 조정용 | holdout | 차이 |\n|---|---|---|---|")
        for k, name in [("accuracy", "라우터 정확도"), ("macro_f1", "라우터 macro F1"), ("processing_pass", "처리 채점 통과"),
                        ("e2e", "끝까지 맞은 비율"), ("handoff_rate", "넘긴 비율")]:
            a, b = t.get(k), h.get(k)
            fmt = (lambda x: "—" if x is None else f"{x:.2f}") if k == "macro_f1" else pct
            diff = "—" if a is None or b is None else (f"{b - a:+.2f}" if k == "macro_f1" else f"{(b - a) * 100:+.0f}%p")
            o.append(f"| {name} | {fmt(a)} | {fmt(b)} | {diff} |")
        o.append("\nholdout 점수가 조정용보다 크게 낮으면 조정용에 맞춰 고친 부분이 있다는 뜻입니다.\n")
    o.append("## 1. 라우터 비교 (같은 문장, 같은 투표)\n")
    o.append("| 변형 | 설명 | 정확도 | macro F1 | LLM 호출 비율 | 문장당 평균 시간 | 토큰 | 비용(USD) |\n|---|---|---|---|---|---|---|---|")
    for v, m in vt.items():
        o.append(f"| {v} | {VARIANTS[v]} | {pct(m['accuracy'])} | {m['macro_f1']:.2f} | {pct(m['llm_share'])} | {m['avg_ms'] / 1000:.2f}초 | {m['tokens']:,} | {m['usd']:.4f} |")
    o.append("\n범주별 F1:\n")
    o.append("| 변형 | " + " | ".join(L) + " |\n|---|" + "---|" * len(L))
    for v, m in vt.items():
        o.append(f"| {v} | " + " | ".join(f"{m['f1'].get(l, 0):.2f}" for l in L) + " |")
    o.append(f"\n고른 라우터: **{final_v} {VARIANTS[final_v]}**\n")
    o.append("\n### 혼동 행렬\n")
    for v in ("R1", "L1", "L2", final_v):
        o.append(f"**{v} · {VARIANTS[v]}**\n")
        if pngs.get(v):
            o.append(f"![{v}]({pngs[v]})\n")
        o.append(cm_md(vt[v]["cm"]) + "\n")
    o.append("### 변형별로 틀린 문장\n")
    o.append("| id | 입력 | 정답 | " + " | ".join(vt) + " |\n|---|---|---|" + "---|" * len(vt))
    for k, r in enumerate(rows):
        preds = [vt[v]["preds"][k] for v in vt]
        if any(p != r["label"] for p in preds):
            o.append(f"| {r['id']} | {r['text']} | {r['label']} | " + " | ".join(("✓" if p == r["label"] else SHORT[p]) for p in preds) + " |")

    o.append("\n## 2. 확신도 확인 — 애매한 입력에서 실제로 낮게 나오는가\n")
    o.append("LLM v2 투표의 확신도(같은 답이 나온 비율) 평균입니다.\n")
    o.append("| 입력 종류 | 건수 | 평균 확신도 | 1.0 미만 건수 |\n|---|---|---|---|")
    names = {"clear": "분명한 입력", "tricky": "단어 함정(설비·저녁 등)", "ambiguous": "애매·넘김이 정답", "out": "범위 밖"}
    for k, v in conf_by_kind.items():
        o.append(f"| {names.get(k, k)} | {len(v)} | {sum(v) / len(v):.2f} | {sum(x < 1 for x in v)} |")

    o.append("\n## 3. 넘기기 기준 τ 표\n")
    o.append("범주를 고른 뒤 넘길지 정하는 노드만 바꿔 가며 쟀습니다. 위험 단어·범위 밖·금액 한도·정보 부족으로 넘기는 것은 τ와 상관없이 같습니다.\n")
    o.append("| τ | 자동 처리 | 자동 처리 중 범주 정확도 | 넘겨야 할 것을 넘긴 비율 | 넘기지 말아야 할 것을 넘긴 비율 | 결정 정확도 |\n|---|---|---|---|---|---|")
    for x in tt:
        o.append(f"| {x['tau']:.1f}{' ← 고름' if x['tau'] == tau else ''} | {pct(x['auto_rate'])} | {pct(x['auto_acc'])} | {pct(x['handoff_recall'])} | {pct(x['wrong_handoff'])} | {pct(x['decision_acc'])} |")

    o.append("\n## 4. 처리 결과 채점\n")
    o.append("채점 기준(평가셋을 만들 때 미리 적음): 문장마다 `must_include`(반드시 담을 값)와 `must_not_include`(담으면 안 되는 값)를 코드로 확인하고, "
             "LLM 채점기가 `prompts/judge.md`의 네 기준(요청 일치 · 근거 일치 · 형식 · 짐작 금지)으로 한 번 더 봅니다.\n")
    o.append(f"### 채점기 검증 (data/judge_calibration.csv)\n\n모범 답안 통과 {pct(cstat['golden_pass'])} · 나쁜 답안 걸러냄 {pct(cstat['bad_caught'])} · 일치율 {pct(cstat['agreement'])} → "
             f"**{'채점기를 믿고 씀' if cstat['trusted'] else '채점기를 믿기 어려워 코드 검사만 점수에 씀'}**\n")
    o.append("| id | 기대 | 채점기 | 맞음 | 답안 설명 | 채점기 이유 |\n|---|---|---|---|---|---|")
    for c in calib:
        o.append(f"| {c['id']} | {c['expected']} | {c['got']} | {'✓' if c['match'] else '✗'} | {c['why']} | {c['reason']} |")
    processed = [i for i in items if i["code_ok"] is not None]
    o.append(f"\n### 문장별 결과 (τ {tau})\n")
    o.append(f"처리한 {len(processed)}건 중 통과 {sum(i['ok'] for i in processed)}건 · 넘겨야 할 {sum(i['should_handoff'] for i in items)}건 중 넘김 {sum(i['ok'] for i in items if i['should_handoff'])}건 · "
             f"끝까지 맞은 비율 {pct(sum(i['ok'] for i in items) / len(items))}\n")
    o.append("| id | 입력 | 정답 → 예측 | 확신도 | 넘김 | 코드 검사 | 채점기 | 결과 |\n|---|---|---|---|---|---|---|---|")
    for i in items:
        code = "—" if i["code_ok"] is None else ("통과" if i["code_ok"] else "빠짐: " + ", ".join(i["missing"] + [f"있으면 안 됨: {p}" for p in i["present"]]))
        jd = "—" if i["judge_ok"] is None else ("통과" if i["judge_ok"] else "탈락: " + i["judge_reason"])
        hand = ("넘김: " + i["reason"]) if i["handoff"] else "처리"
        res = i["result"].replace("|", "/")[:90]
        o.append(f"| {i['id']}{' ✗' if not i['ok'] else ''} | {i['text']} | {i['gold']} → {i['pred']} | {i['conf']:.1f} | {hand} | {code} | {jd} | {res} |")

    o.append("\n## 5. 범주별 처리 비용과 시간\n")
    o.append("| 범주 | 처리 건수 | 건당 LLM 호출 | 건당 토큰 | 건당 비용(USD) | 건당 LLM 시간 |\n|---|---|---|---|---|---|")
    for c in L:
        a = costs.get(c)
        if a and a["n"]:
            usd = f"{a['usd'] / a['n']:.5f}" if a["usd_known"] else "단가 미설정"
            o.append(f"| {c} | {a['n']} | {a['calls'] / a['n']:.1f} | {a['tokens'] / a['n']:,.0f} | {usd} | {a['ms'] / a['n'] / 1000:.1f}초 |")
    o.append("\n## 6. 틀린 사례 (자동으로 나눈 원인 — 직접 읽고 REPORT.md에 고쳐 적음)\n")
    fails = [i for i in items if not i["ok"]]
    if not fails:
        o.append("없음\n")
    else:
        o.append("| id | 입력 | 원인(자동) | 넘긴 이유 · 빠진 내용 · 채점기 메모 |\n|---|---|---|---|")
        for i in fails:
            detail = "; ".join(x for x in [i["reason"], ", ".join(i["missing"]), ", ".join(i["present"]), i["judge_reason"]] if x)
            o.append(f"| {i['id']} | {i['text']} | {i['cause']} | {detail} |")
    (OUTDIR / f"{split}_report.md").write_text("\n".join(o) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
