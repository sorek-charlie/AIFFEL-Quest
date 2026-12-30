"""데모 화면: 질문을 넣으면 팀(또는 단일 에이전트)이 실행되고, 결과 옆에 과제 목록·워커별 지시와 결과·다시 맡긴 일·시간 막대가 보인다.

  python app.py            → http://127.0.0.1:8765
API 키는 서버(.env)에만 있고 화면 코드에는 들어가지 않는다.
"""
import json
import os
import sys
import threading
import uuid
import webbrowser

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import config as C
from agents import PROGRESS

app = FastAPI(title="침출수 특허 에이전트 팀")
WEB = C.ROOT / "web"
app.mount("/web", StaticFiles(directory=WEB), name="web")
JOBS: dict[str, dict] = {}


class RunReq(BaseModel):
    question: str
    system: str = "team"      # team | single | both


@app.get("/")
def index():
    return FileResponse(WEB / "index.html")


@app.get("/api/info")
def info():
    stats = C.DATA / "corpus_stats.json"
    return {"models": {"coordinator": C.BIG_MODEL, "worker": C.SMALL_MODEL, "single": C.BASELINE_MODEL},
            "mock": C.MOCK, "key": bool(os.getenv("OPENAI_API_KEY")), "key_source": C.KEY_SOURCE,
            "limits": {"MAX_TASKS": C.MAX_TASKS, "MAX_PATENTS_PER_TASK": C.MAX_PATENTS_PER_TASK,
                       "WORKER_READ_LIMIT": C.WORKER_READ_LIMIT, "READ_BATCH": C.READ_BATCH, "MAX_REDO": C.MAX_REDO},
            "corpus": json.loads(stats.read_text(encoding="utf-8")) if stats.exists() else {}}


@app.get("/api/inputs")
def inputs():
    return json.loads((C.DATA / "inputs.json").read_text(encoding="utf-8"))


@app.get("/api/runs")
def runs():
    out = []
    for f in sorted(C.RUNS.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        out.append({"name": f.stem, "system": r.get("system"), "question": r.get("question", "")[:80],
                    "seconds": r.get("seconds"), "tokens": sum(r.get("tokens", {}).values()), "mock": r.get("mock")})
    return out


@app.get("/api/runs/{name}")
def run_file(name: str):
    f = C.RUNS / f"{name}.json"
    if not f.exists() or f.parent != C.RUNS:
        raise HTTPException(404)
    return json.loads(f.read_text(encoding="utf-8"))


@app.get("/api/compare")
def compare():
    f = C.OUTPUT / "compare.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def _job(job_id: str, question: str, system: str):
    from baseline import run_baseline
    from compare import save
    from graph import run_team
    try:
        if system in ("team", "both"):
            t = run_team(question, run_id=job_id)
            save(t, f"live_{job_id}_team")
            JOBS[job_id]["files"].append(f"live_{job_id}_team")
            budget = (t["tool_calls"]["search"], t["tool_calls"]["read"])
        else:
            budget = (3, 12)
        if system in ("single", "both"):
            s = run_baseline(question, *budget, run_id=job_id + "s")
            save(s, f"live_{job_id}_single")
            JOBS[job_id]["files"].append(f"live_{job_id}_single")
        JOBS[job_id]["status"] = "done"
    except Exception as e:
        JOBS[job_id].update(status="error", error=C.safe_error(e))


@app.post("/api/run")
def start(req: RunReq):
    if not req.question.strip():
        raise HTTPException(400, "질문을 넣어 주세요")
    if not C.MOCK and not os.getenv("OPENAI_API_KEY"):
        raise HTTPException(400, "OPENAI_API_KEY 가 없습니다. 폴더의 .env 에 넣어 주세요.")
    job_id = uuid.uuid4().hex[:10]
    JOBS[job_id] = {"status": "running", "files": [], "system": req.system}
    threading.Thread(target=_job, args=(job_id, req.question.strip(), req.system), daemon=True).start()
    return {"job": job_id}


@app.get("/api/progress/{job_id}")
def progress(job_id: str):
    j = JOBS.get(job_id)
    if not j:
        raise HTTPException(404)
    ev = PROGRESS.get(job_id, []) + PROGRESS.get(job_id + "s", [])
    return {**j, "events": ev}


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8765"))
    if "--no-browser" not in sys.argv:
        threading.Timer(1.2, lambda: webbrowser.open(f"http://127.0.0.1:{port}/")).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
