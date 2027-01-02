"""데모 화면 서버 (FastAPI). 대기 목록과 승인 화면을 보여 주고, 답을 받아 멈춘 자리부터 이어 간다.

  python app.py   →  http://127.0.0.1:8796
"""
import csv
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from agent import ACTIONS, MODE, Agent
from catalog import KINDS, RELATIONS, ROUTE, documents, purposes
from config import DATA, GATE_PRESET, KEY_SOURCE, MAX_REJUDGE, MOCK, ROOT, safe_error
from gate import CRITERIA, PRESET_NAMES, PRESETS

agent = Agent()
LOG = ROOT / "output" / "app_log.txt"


def log(text):
    """시작·오류 기록. 기록하지 못해도 화면은 계속 뜬다."""
    import time
    try:
        LOG.parent.mkdir(exist_ok=True)
        with LOG.open("a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")
    except OSError:
        pass


PORT = int(os.getenv("APP_PORT") or 8796)



@asynccontextmanager
async def lifespan(_app):
    log(f"서버 시작: http://127.0.0.1:{PORT} ({MODE}, 키: {KEY_SOURCE}, 대기 {sum(1 for x in agent.listing() if x['waiting'])}건)")
    yield


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)


class Subject(BaseModel):
    token: str = Field(min_length=1, max_length=8)
    kind: str
    relation: str
    label: str = Field(default="", max_length=40)


class NewRequest(BaseModel):
    purpose_text: str = Field(min_length=2, max_length=300)
    memo: str = Field(default="", max_length=300)
    requester: str = Field(default="", max_length=40)
    subjects: list[Subject] = Field(min_length=1, max_length=6)


class Answer(BaseModel):
    action: str
    note: str = Field(default="", max_length=300)
    instruction: str = Field(default="", max_length=300)
    remove: list[str] = []
    add: list[dict] = []


@app.get("/")
def home():
    return FileResponse(ROOT / "web" / "index.html")


@app.get("/api/meta")
def meta():
    return {"mode": MODE, "mock": MOCK, "key_source": KEY_SOURCE, "preset": GATE_PRESET,
            "preset_name": PRESET_NAMES[GATE_PRESET], "preset_rules": PRESETS[GATE_PRESET],
            "criteria": {k: {"name": v[0], "source": v[1], "desc": v[2], "risk": v[3]} for k, v in CRITERIA.items()},
            "max_rejudge": MAX_REJUDGE, "kinds": KINDS, "relations": RELATIONS, "routes": ROUTE, "actions": ACTIONS,
            "catalog": [{k: d[k] for k in ("code", "name", "route", "owner", "fee_text", "fee_won", "sensitive")} for d in documents().values()],
            "purposes": [{"id": p["id"], "name": p["name"], "docs": p["docs"]} for p in purposes().values()]}


@app.get("/api/samples")
def samples():
    with open(DATA / "evalset.csv", encoding="utf-8") as f:
        return [{k: r[k] for k in ("id", "purpose_text", "memo", "requester", "subjects")} for r in csv.DictReader(f)]


@app.get("/api/requests")
def listing():
    return agent.listing()


@app.post("/api/requests")
def create(req: NewRequest):
    for s in req.subjects:
        if s.kind not in KINDS or s.relation not in RELATIONS:
            raise HTTPException(422, "대상의 종류나 관계가 목록에 없습니다")
    try:
        tid = agent.start(req.model_dump())
    except Exception as e:
        raise HTTPException(502, "계획을 세우지 못했습니다: " + safe_error(e))
    return view(tid)


@app.get("/api/requests/{tid}")
def view(tid: str):
    if tid not in agent.thread_ids():
        raise HTTPException(404, "없는 요청입니다")
    v = agent.snapshot(tid)
    v.pop("usage", None)
    return v


@app.post("/api/requests/{tid}/answer")
def answer(tid: str, ans: Answer):
    if ans.action not in ACTIONS:
        raise HTTPException(422, "응답은 승인·수정 후 승인·반려·다시 판정 가운데 하나입니다")
    if ans.action == "rejudge" and not ans.instruction.strip():
        raise HTTPException(422, "다시 판정에는 지시를 적어 주세요")
    try:
        agent.resume(tid, ans.model_dump())
    except ValueError as e:
        raise HTTPException(409, str(e))
    except Exception as e:
        raise HTTPException(502, "이어 가지 못했습니다: " + safe_error(e))
    return view(tid)


if __name__ == "__main__":
    import socket
    import traceback

    import uvicorn
    try:
        with socket.socket() as s:      # 이미 다른 프로그램이 이 포트를 쓰고 있으면 알려 준다
            s.bind(("127.0.0.1", PORT))
    except OSError:
        msg = f"포트 {PORT}을 다른 프로그램이 쓰고 있습니다. 앞서 연 실행_데모 창을 닫고 다시 실행하세요."
        print(msg, flush=True)
        log(msg)
        raise SystemExit(1)
    print(f"승인 화면: http://127.0.0.1:{PORT}  ({MODE}, 키: {KEY_SOURCE})", flush=True)
    print("이 창을 닫으면 화면이 꺼집니다. 창 안을 마우스로 누르면 멈출 수 있으니 누르지 마세요.", flush=True)
    try:
        uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
    except Exception:
        log("서버 오류:\n" + traceback.format_exc())
        raise
