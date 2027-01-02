"""바깥으로 나가는 단계: 서류 주인에게 인증 요청 발송, 수수료 결제, 기관에 발급 요청.

설계도의 issuer(위임 발급 업체 API)를 대신하는 '가짜 기관 서버'다. 실제로는 아무 데도 보내지 않고 outbox.jsonl 에 적는다.
같은 요청(thread_id)을 두 번 보내지 않도록, 이미 보낸 기록이 있으면 그 영수증을 그대로 돌려준다.
"""
import json
import threading
import time

from catalog import effects
from config import OUTBOX

_lock = threading.Lock()


def sent(thread_id: str) -> dict | None:
    if not OUTBOX.exists():
        return None
    for line in OUTBOX.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            if r["thread_id"] == thread_id:
                return r
    return None


def send(thread_id: str, request: dict, docs: list[dict], approved_by: str) -> dict:
    with _lock:
        old = sent(thread_id)
        if old:
            return old | {"duplicate_blocked": True}
        eff = effects(docs, request["subjects"])
        receipt = {"thread_id": thread_id, "time": time.strftime("%Y-%m-%d %H:%M:%S"), "approved_by": approved_by,
                   "auth_requests": [f"{a['who']} ({'·'.join(a['docs'])})" for a in eff["auth_requests"]],
                   "payment_won": eff["payment_won"], "unknown_fee": eff["unknown_fee"],
                   "issue_docs": eff["issue_docs"], "guide_docs": eff["guide_docs"]}
        with OUTBOX.open("a", encoding="utf-8") as f:
            f.write(json.dumps(receipt, ensure_ascii=False) + "\n")
        return receipt
