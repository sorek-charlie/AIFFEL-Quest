"""서류 카탈로그(69종)와 목적 묶음. 서류 일괄 발급 웹앱 설계도(D-02 카탈로그, 목적 묶음)에서 가져온 표다."""
import csv
from functools import lru_cache

from config import CATALOG

ROUTE = {"A": "공개 API (무료, 즉시)", "B": "인증 발급 (서류 주인 인증 후)", "C": "유료 발급 (결제 후)", "D": "바로가기 (창구 안내)"}

# 요청에 적는 대상의 관계. 앞의 넷은 고객 쪽, 뒤의 넷은 고객이 아닌 사람(제3자)이다.
CLIENT_SIDE = ["고객 본인", "고객 회사", "고객 회사 대표", "고객 소유"]
THIRD_PARTY = ["고객 가족", "고객 가족 소유", "거래 상대방", "거래 상대 소유"]
RELATIONS = CLIENT_SIDE + THIRD_PARTY
KINDS = ["개인", "개인사업자", "법인", "부동산", "차량"]

# 서류 앞 글자별로 받을 수 있는 대상 종류
DOC_KINDS = {"P": {"개인"}, "S": {"개인사업자", "법인"}, "T": {"개인사업자", "법인"}, "C": {"법인", "개인사업자"},
             "R": {"부동산"}, "F": {"법인", "개인사업자"}, "V": {"차량"}}


@lru_cache(maxsize=1)
def documents() -> dict:
    with open(CATALOG / "documents.csv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["fee_won"] = int(r["fee_won"])
    return {r["code"]: r for r in rows}


@lru_cache(maxsize=1)
def purposes() -> dict:
    with open(CATALOG / "purposes.csv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["docs"] = r["docs"].split()
    return {r["id"]: r for r in rows}


def parse_subjects(text: str) -> list[dict]:
    """'S1|법인|고객 회사|(주)한빛정밀;S2|개인|...' → 대상 목록."""
    out = []
    for part in [p for p in (text or "").split(";") if p.strip()]:
        token, kind, relation, label = (part.split("|") + ["", "", "", ""])[:4]
        out.append({"token": token.strip(), "kind": kind.strip(), "relation": relation.strip(), "label": label.strip()})
    return out


def subjects_text(subjects: list[dict]) -> str:
    return ";".join(f"{s['token']}|{s['kind']}|{s['relation']}|{s['label']}" for s in subjects)


def is_third_party(relation: str) -> bool:
    return relation in THIRD_PARTY


def catalog_table() -> str:
    """LLM에게 주는 카탈로그 표 (코드 | 이름 | 받는 길 | 인증하는 사람 | 수수료)."""
    lines = ["코드 | 서류 | 받는 길 | 인증하는 사람 | 수수료"]
    for d in documents().values():
        fee = d["fee_text"]
        lines.append(f"{d['code']} | {d['name']} | {d['route']} | {d['owner']} | {fee}")
    return "\n".join(lines)


def purposes_table() -> str:
    lines = ["목적 id | 목적 | 기본 서류 묶음 | 대상"]
    for p in purposes().values():
        lines.append(f"{p['id']} | {p['name']} | {' '.join(p['docs']) or '(사용자가 말한 서류만)'} | {p['subject_kinds']}")
    return "\n".join(lines)


def effects(plan_docs: list[dict], subjects: list[dict]) -> dict:
    """통과시키면 일어날 일: 누구에게 인증 요청이 가고, 얼마가 결제되고, 무엇이 발급되는가 (코드가 계산)."""
    docs, subj = documents(), {s["token"]: s for s in subjects}
    auth, pay, unknown_fee, issue, guide = {}, 0, [], [], []
    for item in plan_docs:
        d = docs.get(item["code"])
        if not d:
            continue
        s = subj.get(item.get("subject"), {})
        who = s.get("label") or item.get("subject") or "?"
        if d["route"] == "B" and d["owner"] != "대행자":
            auth.setdefault(item.get("subject"), {"who": who, "relation": s.get("relation", "?"), "docs": []})["docs"].append(d["code"])
        if d["route"] == "C":
            if d["fee_won"] < 0:
                unknown_fee.append(d["code"])
            else:
                pay += d["fee_won"]
        if d["route"] == "D":
            guide.append(d["code"])
        else:
            issue.append(d["code"])
    return {"auth_requests": list(auth.values()), "payment_won": pay, "unknown_fee": unknown_fee,
            "issue_docs": issue, "guide_docs": guide}
