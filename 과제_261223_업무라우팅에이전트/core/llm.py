"""LLM 호출. OpenAI Chat Completions를 쓰고, 호출마다 토큰·비용·시간을 기록한다.

- 키는 .env의 OPENAI_API_KEY에서만 읽는다.
- 모델이 받지 않는 옵션(reasoning_effort=none, temperature, n)은 오류 메시지를 보고 하나씩 빼고 다시 부른다.
  어떤 옵션을 뺐는지는 /api/health와 평가 보고서에 남는다.
- LLM_PROVIDER=fake 이면 인터넷 없이 배선만 시험하는 가짜 모델을 쓴다(점수 보고에는 쓰지 않는다).
"""
import hashlib
import json
import os
import re
import time

from . import config

EFFORT_LADDER = ["none", "minimal", "low"]


class LLMUnavailable(RuntimeError):
    """키가 없거나 서버에 닿지 않을 때."""


class Reply:
    def __init__(self, contents, tool_calls, usage, ms, model, used):
        self.contents = contents        # 선택지별 본문
        self.tool_calls = tool_calls    # 첫 선택지의 도구 호출 [{id, name, args}]
        self.usage = usage              # {prompt, completion}
        self.ms = ms
        self.model = model
        self.used = used                # 실제로 쓴 옵션

    def json(self, i=0):
        return parse_json(self.contents[i] if i < len(self.contents) else "")


def parse_json(text):
    if not text:
        return {}
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except json.JSONDecodeError:
                return {}
    return {}


def cost_usd(model, usage):
    p = config.prices().get(model)
    if not p:
        return None
    return round(usage["prompt"] / 1e6 * p[0] + usage["completion"] / 1e6 * p[1], 6)


class OpenAIChat:
    name = "openai"

    def __init__(self):
        key = os.getenv("OPENAI_API_KEY", "").strip()
        if not key or "여기에" in key:
            raise LLMUnavailable(".env 파일에 OPENAI_API_KEY가 없습니다. .env.example을 .env로 복사하고 키를 넣은 뒤 서버를 다시 켜 주세요.")
        from openai import OpenAI
        self.client = OpenAI(api_key=key, timeout=90, max_retries=2)
        self.effort = {}         # 모델별로 받아 준 reasoning_effort
        self.dropped = {}        # 모델별로 뺀 옵션
        self.no_n = set()        # n을 받지 않는 모델

    def status(self):
        models = set(self.effort) | set(self.dropped) | self.no_n
        return {m: {"reasoning_effort": self.effort.get(m, config.REASONING_EFFORT),
                    "빼고 부른 옵션": sorted(self.dropped.get(m, set())),
                    "투표 호출": "한 번씩 따로" if m in self.no_n else "n개를 한 번에"} for m in sorted(models)}

    def call(self, *, model, messages, temperature=None, n=1, json_mode=False,
             tools=None, tool_choice=None, max_tokens=900):
        import openai
        if n > 1 and model in self.no_n:
            return self._loop_n(model=model, messages=messages, temperature=temperature, n=n,
                                json_mode=json_mode, max_tokens=max_tokens)
        dropped = self.dropped.setdefault(model, set())
        effort = self.effort.get(model, config.REASONING_EFFORT)
        for _ in range(6):
            opt = {"model": model, "messages": messages}
            if effort:
                opt["reasoning_effort"] = effort
            if temperature is not None and "temperature" not in dropped:
                opt["temperature"] = temperature
            if n > 1:
                opt["n"] = n
            if json_mode:
                opt["response_format"] = {"type": "json_object"}
            if tools:
                opt["tools"] = tools
                if tool_choice:
                    opt["tool_choice"] = tool_choice
            # 추론을 켜면 추론 토큰도 출력 한도에 들어가므로 넉넉히 준다
            opt["max_completion_tokens"] = max_tokens if effort == "none" else max(max_tokens, 4000)
            t0 = time.perf_counter()
            try:
                r = self.client.chat.completions.create(**opt)
            except openai.AuthenticationError as e:
                raise LLMUnavailable("OpenAI 키가 맞지 않습니다(401). .env의 OPENAI_API_KEY를 확인해 주세요.") from e
            except openai.APIConnectionError as e:
                raise LLMUnavailable("OpenAI 서버에 연결하지 못했습니다. 인터넷 연결을 확인해 주세요.") from e
            except openai.NotFoundError as e:
                raise LLMUnavailable(f"모델 '{model}'을 쓸 수 없습니다. .env의 MODEL_ 값을 계정에서 쓸 수 있는 모델로 바꿔 주세요.") from e
            except openai.BadRequestError as e:
                param = str(getattr(e, "param", "") or "").lower()
                msg = str(e).lower()
                if n > 1 and (param == "n" or re.search(r"'n'|\"n\"", msg)):
                    self.no_n.add(model)
                    return self._loop_n(model=model, messages=messages, temperature=temperature, n=n,
                                        json_mode=json_mode, max_tokens=max_tokens)
                if "temperature" in opt and (param == "temperature" or ("temperature" in msg and "reasoning_effort" not in msg)):
                    dropped.add("temperature")
                    continue
                if effort and (param == "reasoning_effort" or "reasoning_effort" in msg or "reasoning effort" in msg):
                    nxt = EFFORT_LADDER.index(effort) + 1 if effort in EFFORT_LADDER else len(EFFORT_LADDER)
                    effort = EFFORT_LADDER[nxt] if nxt < len(EFFORT_LADDER) else None
                    self.effort[model] = effort
                    continue
                if "temperature" in opt and "temperature" in msg:
                    dropped.add("temperature")
                    continue
                raise
            ms = int((time.perf_counter() - t0) * 1000)
            self.effort[model] = effort
            contents = [c.message.content or "" for c in r.choices]
            calls = []
            for tc in (r.choices[0].message.tool_calls or []):
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {}
                calls.append({"id": tc.id, "name": tc.function.name, "args": args})
            u = r.usage
            usage = {"prompt": getattr(u, "prompt_tokens", 0) or 0, "completion": getattr(u, "completion_tokens", 0) or 0}
            used = {"reasoning_effort": effort, "temperature": opt.get("temperature"), "n": n}
            return Reply(contents, calls, usage, ms, model, used)
        raise RuntimeError("모델 옵션을 맞추지 못했습니다.")

    def _loop_n(self, *, model, messages, temperature, n, json_mode, max_tokens):
        contents, usage, ms, used = [], {"prompt": 0, "completion": 0}, 0, {}
        for _ in range(n):
            r = self.call(model=model, messages=messages, temperature=temperature, n=1,
                          json_mode=json_mode, max_tokens=max_tokens)
            contents += r.contents
            usage = {k: usage[k] + r.usage[k] for k in usage}
            ms += r.ms
            used = r.used | {"n": f"{n}번 따로 호출"}
        return Reply(contents, [], usage, ms, model, used)


class FakeChat:
    """인터넷 없이 배선을 시험하는 가짜 모델. 단어를 보고 그럴듯한 값을 돌려준다. 점수 보고에 쓰지 않는다."""
    name = "fake"

    def status(self):
        return {"fake": {"설명": "오프라인 시험용 가짜 모델"}}

    def call(self, *, model, messages, temperature=None, n=1, json_mode=False,
             tools=None, tool_choice=None, max_tokens=900):
        from . import rules
        sys_txt = messages[0]["content"]
        user = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        h = int(hashlib.md5(user.encode()).hexdigest(), 16)
        usage = {"prompt": len(sys_txt + user) // 2, "completion": 40}
        if "분류기" in sys_txt or "분류한다" in sys_txt:
            strong, weak = rules.strong_weak(user)
            guess = (strong or weak or [config.OUT])[0]
            if re.search(r"미팅|회의|예약|방문", user) and re.search(r"잡아|등록|하자|예약", user):
                guess = "일정"
            outs = []
            for i in range(n):
                v = guess if (h >> i) % 7 else config.OUT
                outs.append(json.dumps({"category": v, "secondary": [], "reason": "가짜"}, ensure_ascii=False))
            return Reply(outs, [], usage, 5, model, {"fake": True})
        if "채점" in sys_txt:
            return Reply([json.dumps({"pass": "탈락" not in user, "failed": [], "reason": "가짜 채점"}, ensure_ascii=False)], [], usage, 5, model, {"fake": True})
        if tools and isinstance(tool_choice, dict):
            fn = tools[0]["function"]["name"]
            if fn == "create_event":
                today = config.today()
                d = rules.parse_date(user, today)
                args = {"title": "미팅", "date": d.isoformat() if d else None, "time": rules.parse_time(user),
                        "place": None, "attendees": []}
            elif fn == "append_expense":
                args = {"amount": rules.amount_of(user), "date": config.today().isoformat(), "vendor": "확인 필요",
                        "account": "복리후생비", "payment": "카드"}
            else:
                args = {"query": user}
            return Reply([""], [{"id": "call_1", "name": fn, "args": args}], usage, 5, model, {"fake": True})
        # 근거를 받은 뒤의 답
        tool_txt = next((m["content"] for m in reversed(messages) if m["role"] == "tool"), "")
        lines = [l.strip("- ").strip() for l in tool_txt.splitlines() if l.strip().startswith("-")]
        fm = re.search(r"파일: (\S+)", tool_txt)
        sm = re.search(r"부분: (.+)", tool_txt)
        if "기술 담당" in sys_txt:
            out = {"key": "RO", "steps": lines[:3] or [], "caution": (lines[-1] if lines else ""),
                   "file": fm[1] if fm else "", "section": sm[1].strip() if sm else "근거 없음", "used_lines": lines[:2]}
        else:
            out = {"answer": lines[:1], "file": fm[1] if fm else "", "section": sm[1].strip() if sm else "근거 없음",
                   "used_lines": lines[:1]}
        return Reply([json.dumps(out, ensure_ascii=False)], [], usage, 5, model, {"fake": True})


_client = None


def get_llm():
    global _client
    if _client is None:
        _client = FakeChat() if config.LLM_PROVIDER == "fake" else OpenAIChat()
    return _client


def reset():
    global _client
    _client = None
