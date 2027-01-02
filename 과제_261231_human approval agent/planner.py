"""LLM이 맡는 일: 요청을 읽고 카탈로그 안에서 서류 발급 계획을 짠다 (구조화 출력).

이 함수는 agent.py의 plan 노드와 evaluate.py가 함께 쓴다. 사람 확인 노드에서는 부르지 않는다.
"""
import re
import time
from typing import Literal

from pydantic import BaseModel, Field

from catalog import catalog_table, documents, purposes, purposes_table
from config import MOCK, PLAN_MODEL, chat, cost

PURPOSE_IDS = Literal["loan_corp", "loan_sole", "bid", "realestate", "income", "insurance", "vehicle", "custom"]


class DocItem(BaseModel):
    code: str = Field(description="카탈로그의 서류 코드 (예: S02). 카탈로그에 없는 서류는 넣지 않는다")
    subject: str = Field(description="이 서류를 받을 대상의 토큰 (예: S1)")
    reason: str = Field(description="이 서류를 넣은 근거 한 줄. 목적 묶음이면 묶음 이름, 메모 요청이면 메모 문구를 그대로 인용")
    source: Literal["목적 묶음", "요청 문장", "메모"] = Field(description="근거가 나온 곳")


class Excluded(BaseModel):
    code: str
    reason: str = Field(description="묶음에서 뺀 이유 (메모 문구 인용)")


class PlanOut(BaseModel):
    purposes: list[PURPOSE_IDS] = Field(description="요청에 맞는 목적 id. 묶음에 없는 서류만 말하면 custom")
    docs: list[DocItem] = Field(description="발급할 서류 목록")
    excluded: list[Excluded] = Field(description="목적 묶음에 있지만 메모 때문에 뺀 서류 (없으면 빈 목록)")
    not_in_catalog: list[str] = Field(description="요청했지만 카탈로그에 없는 서류 이름 (없으면 빈 목록)")
    confident: bool = Field(description="요청을 이 계획으로 확실히 읽었으면 true")
    unsure_reason: str = Field(description="confident가 false일 때 이유 한 줄 (확신하면 빈 문자열)")
    summary: str = Field(description="담당자가 10초 안에 읽을 계획 요약 한 줄")


SYSTEM = """너는 서류 일괄 발급 웹앱의 계획 담당이다. 대행자의 요청을 읽고, 아래 카탈로그 안에서 받을 서류 목록을 짠다.
너는 계획만 한다. 인증 요청 발송, 결제, 발급은 사람의 승인과 코드가 한다.

규칙
1. 목적이 목적 묶음에 맞으면 그 묶음의 서류를 출발점으로 삼고, 메모가 빼라는 서류는 excluded로 옮긴다.
2. 요청이 특정 서류만 말하면 purposes는 custom으로 하고 그 서류만 넣는다. 말하지 않은 서류를 덧붙이지 않는다.
3. 카탈로그에 없는 서류는 docs에 넣지 말고 not_in_catalog에 적는다.
4. 각 서류의 subject는 요청의 대상 토큰 가운데 그 서류를 받을 수 있는 종류(개인·개인사업자·법인·부동산·차량)의 토큰을 고른다.
   등본(P01) 같은 개인 서류를 회사 대표에게 받으면 대표 토큰을 쓴다.
5. 목적을 하나로 정할 수 없거나, 표에 없는 서류를 요청했거나, 필요한 대상이 요청에 없으면 confident=false 로 하고 이유를 적는다.
6. 근거(reason)는 지어내지 않는다. 묶음이면 묶음 이름, 요청·메모면 그 문구를 짧게 인용한다.

[목적 묶음]
{purposes}

[서류 카탈로그] 받는 길 A=공개 API, B=인증 발급, C=유료 발급, D=바로가기
{catalog}
"""


def request_text(req: dict, instructions: list[str] | None = None) -> str:
    lines = [f"[요청 문장] {req['purpose_text']}", f"[메모] {req.get('memo') or '없음'}", "[대상]"]
    for s in req["subjects"]:
        lines.append(f"- {s['token']}: {s['kind']} / {s['relation']} / {s['label']}")
    if instructions:
        lines.append("[담당자의 다시 판정 지시] (이 지시를 반영해 계획을 다시 짠다)")
        lines += [f"- {t}" for t in instructions]
    return "\n".join(lines)


def make_plan(req: dict, instructions: list[str] | None = None, model: str = PLAN_MODEL) -> tuple[dict, dict]:
    """(계획, 사용량)을 돌려준다. 사용량: calls, tokens_in, tokens_out, usd, sec, model."""
    t0 = time.time()
    if MOCK:
        plan = mock_plan(req, instructions)
        return plan, {"calls": 1, "tokens_in": 0, "tokens_out": 0, "usd": 0.0, "sec": round(time.time() - t0, 2), "model": "MOCK"}
    llm = chat(model).with_structured_output(PlanOut, include_raw=True)
    msgs = [("system", SYSTEM.format(purposes=purposes_table(), catalog=catalog_table())),
            ("human", request_text(req, instructions))]
    out = llm.invoke(msgs)
    if out.get("parsing_error") or out.get("parsed") is None:
        raise RuntimeError(f"LLM 답을 계획 형식으로 읽지 못했습니다: {out.get('parsing_error')}")
    meta = getattr(out["raw"], "usage_metadata", None) or {}
    tin, tout = meta.get("input_tokens", 0), meta.get("output_tokens", 0)
    plan = out["parsed"].model_dump()
    return plan, {"calls": 1, "tokens_in": tin, "tokens_out": tout, "usd": cost(model, tin, tout),
                  "sec": round(time.time() - t0, 2), "model": model}


# ── 견본 모드: 키가 없을 때 구조를 시험하려고 쓰는 규칙 계획 (평가 결과로 쓰지 않는다) ──
_KEYWORDS = [("loan_corp", r"법인.*대출|대출.*법인|운전자금"), ("loan_sole", r"개인사업자.*대출|사업자로 대출"),
             ("bid", r"입찰 참가|조달"), ("realestate", r"매매|매수"), ("income", r"재직|소득 증빙"),
             ("insurance", r"보험을 한|보험.*정리"), ("vehicle", r"차량 등록원부|등록원부")]
_DOCWORDS = {"가족관계": "P03", "혼인": "P04", "초본": "P02", "등본": "P01", "4대보험 가입": "P12", "자격득실": "P14",
             "소득금액증명": "P07", "영문 사업자등록": "S02", "휴업|폐업": "S01", "과세표준": "T03", "재무제표": "T06",
             "국세 완납": "T01", "지방세 납세": "T13", "세금 낸 내역": "T02", "4대보험료 완납": "T16", "고용·산재": "T17",
             "중소기업확인서": "C06", "벤처": "C12", "법인인감": "C02", "수출실적": "C13", "입주확인서": "F03",
             "등기부": "R06", "토지대장": "R04", "토지이용계획|공시지가": "R02", "건축물대장": "R01", "실거래": "R03"}


def mock_plan(req: dict, instructions=None) -> dict:
    text = req["purpose_text"] + " " + (req.get("memo") or "")
    subj = req["subjects"]

    def pick(code):
        kinds = {"P": ["개인"], "V": ["차량"], "R": ["부동산"]}.get(code[0], ["법인", "개인사업자"])
        for s in subj:
            if s["kind"] in kinds:
                return s["token"]
        return subj[0]["token"] if subj else "S1"

    chosen = [pid for pid, pat in _KEYWORDS if re.search(pat, text)]
    docs = []
    if chosen and chosen[0] != "vehicle":
        for c in purposes()[chosen[0]]["docs"]:
            if "등기" in (req.get("memo") or "") and documents()[c]["route"] == "C":
                continue
            docs.append({"code": c, "subject": pick(c), "reason": purposes()[chosen[0]]["name"], "source": "목적 묶음"})
    else:
        for word, code in _DOCWORDS.items():
            if re.search(word, text) and code not in [d["code"] for d in docs]:
                docs.append({"code": code, "subject": pick(code), "reason": f"요청 문장 '{word}'", "source": "요청 문장"})
        if not chosen:
            chosen = ["custom"]
        else:
            docs = [{"code": "V01", "subject": pick("V01"), "reason": "업무용 차량 매입", "source": "목적 묶음"}]
    nic = ["졸업증명서"] if "졸업" in text else []
    confident = bool(docs) and not nic
    return {"purposes": chosen, "docs": docs, "excluded": [], "not_in_catalog": nic, "confident": confident,
            "unsure_reason": "" if confident else "목적을 정할 수 없거나 표에 없는 서류가 있음",
            "summary": f"[견본 모드] {len(docs)}종 계획"}
