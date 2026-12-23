"""데모 서버 (FastAPI). 화면(web/)과 API를 함께 띄운다.

실행: start.bat  또는  python -m uvicorn app:app --host 127.0.0.1 --port 8023
열기: http://127.0.0.1:8023

API
  GET  /api/health            서버·모델 상태 (키 값은 보여 주지 않음)
  POST /api/route             {"message": "..."} → 범주, 확신도, 넘기기, 처리 결과, 근거, 판단 과정
  POST /api/confirm           {"run_id": n} → 사람이 확인한 일정·지출만 CSV에 기록
  GET  /api/handoffs          사람에게 넘긴 목록
  POST /api/handoffs/{id}/label {"label": "지출"} → 담당자가 고른 정답 (평가셋 후보로 쌓임)
  GET  /api/history           항목별 최근 기록 20개씩 (화면의 '지난 기록')
  GET  /api/runs/{id}         지난 실행 하나를 다시 보기
  GET  /api/eval/latest       마지막 평가 요약 (reports/latest.json)
"""
import json
import os

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import agent
from core import config, store
from core.llm import LLMUnavailable, get_llm, reset

app = FastAPI(title="업무 메시지 라우터", docs_url="/api/docs", redoc_url=None)


class RouteIn(BaseModel):
    message: str = Field(..., min_length=1, max_length=1000)


class ConfirmIn(BaseModel):
    run_id: int


class LabelIn(BaseModel):
    label: str


@app.get("/api/health")
def health():
    key = os.getenv("OPENAI_API_KEY", "").strip()
    info = {"ok": True, "provider": config.LLM_PROVIDER, "key_set": bool(key and "여기에" not in key),
            "models": {"router": config.MODEL_ROUTER, "일정·지출": config.MODEL_SMALL, "지원사업": config.MODEL_MEDIUM,
                       "설비 기술": config.MODEL_LARGE},
            "tau": config.TAU, "votes": config.VOTES, "rules": config.RULES_VERSION, "prompt": config.ROUTER_PROMPT,
            "today": config.today().isoformat()}
    try:
        info["options"] = get_llm().status()
    except LLMUnavailable as e:
        info["llm_error"] = str(e)
    return info


@app.post("/api/route")
def route(body: RouteIn):
    try:
        s = agent.run(body.message)
    except LLMUnavailable as e:
        reset()
        raise HTTPException(status_code=503, detail=str(e))
    except Exception as e:  # 화면에 원인을 보여 준다
        raise HTTPException(status_code=500, detail=f"처리 중 오류: {type(e).__name__}: {e}")
    run_id = store.save_run(s)
    return JSONResponse(json.loads(json.dumps(agent.to_api(s, run_id), ensure_ascii=False, default=str)))


@app.post("/api/confirm")
def confirm(body: ConfirmIn):
    name, msg = store.confirm_run(body.run_id)
    if not name and "이미" not in msg:
        raise HTTPException(status_code=400, detail=msg)
    return {"ok": True, "file": name, "message": msg}


@app.get("/api/handoffs")
def handoffs():
    return store.list_handoffs()


@app.post("/api/handoffs/{run_id}/label")
def label(run_id: int, body: LabelIn):
    if body.label not in config.LABELS:
        raise HTTPException(status_code=400, detail="알 수 없는 범주입니다.")
    if not store.label_handoff(run_id, body.label):
        raise HTTPException(status_code=404, detail="넘긴 기록을 찾지 못했습니다.")
    return {"ok": True, "message": f"정답을 '{body.label}'(으)로 기록했습니다. data/candidates.csv에 평가셋 후보로 쌓였습니다."}


@app.get("/api/history")
def history(limit: int = 20):
    """항목별 최근 기록 (기본 20개씩)."""
    return store.list_history(limit=max(1, min(limit, 100)))


@app.get("/api/runs/{run_id}")
def run_detail(run_id: int):
    d = store.run_as_api(run_id)
    if not d:
        raise HTTPException(status_code=404, detail="기록을 찾지 못했습니다.")
    return JSONResponse(json.loads(json.dumps(d, ensure_ascii=False, default=str)))


@app.get("/api/eval/latest")
def eval_latest():
    p = config.REPORTS / "latest.json"
    if not p.exists():
        return {"ready": False}
    return json.loads(p.read_text(encoding="utf-8")) | {"ready": True}


@app.get("/reports/{name}")
def report_file(name: str):
    p = (config.REPORTS / name).resolve()
    if config.REPORTS.resolve() not in p.parents or not p.exists():
        raise HTTPException(status_code=404)
    return FileResponse(p)


app.mount("/docs", StaticFiles(directory=config.ROOT / "docs", html=True), name="docs")  # 설계 문서
app.mount("/", StaticFiles(directory=config.ROOT / "web", html=True), name="web")
