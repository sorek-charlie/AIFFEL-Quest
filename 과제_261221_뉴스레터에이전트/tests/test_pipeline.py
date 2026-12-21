"""파이프라인 경계 상황 테스트 (네트워크 없이 가짜 수집 결과로 main()을 끝까지 돌린다).
- 소식 0건인 날에도 안내문을 발행하는가
- 소스 하나가 죽어도 나머지로 진행하는가
- LLM이 요약 도중 계속 실패해도 발행까지 가는가
- 검수 실패가 이어지면 예비 후보가 투입되는가
- 웹훅 발송 형식, HTML 이스케이프, robots.txt 차단
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import newsletter as nl  # noqa: E402

NOW = datetime.now(timezone.utc).isoformat()


def make_item(i, source="zdnet", title=None, summary=None):
    return nl.Item(id=f"t{i}", source=source, source_name=source, title=title or f"AI 에이전트 플랫폼 {i}호 공개",
                   url=f"https://example.com/{i}", published=NOW,
                   rss_summary=summary or (f"[{i}] 국내 기업이 AI 에이전트 플랫폼을 공개했다. 개발자는 API로 써 볼 수 있다. " * 6))


@pytest.fixture
def run(tmp_path, monkeypatch):
    monkeypatch.setattr(nl, "ROOT", tmp_path)
    monkeypatch.setattr(nl, "robots_allows", lambda url: False)  # 원문 요청 안 함

    def _run(items, stats=None, extra=()):
        monkeypatch.setattr(nl, "collect", lambda hours: (items, stats or {"fake": {"count": len(items), "ok": True}}))
        site = tmp_path / "site"
        code = nl.main(["--llm", "rules", "--site", str(site), "--date", "2099-01-01", *extra])
        summary = json.loads((tmp_path / "runs" / "2099-01-01" / "run_summary.json").read_text("utf-8"))
        return code, site, summary
    return _run


def test_zero_items_publishes_notice(run):
    code, site, s = run([])
    assert code == 0 and s["passed"] == 0
    assert "통과한 소식이 없습니다" in (site / "index.html").read_text("utf-8")
    assert (site / "feed.xml").exists()


def test_normal_day_publishes_3_to_5(run):
    items = [make_item(i, source=f"s{i % 3}") for i in range(10)]
    code, site, s = run(items)
    assert code == 0 and 3 <= s["passed"] <= 5
    html = (site / "index.html").read_text("utf-8")
    assert html.count('class="card"') == s["passed"]
    assert "취준생에게 의미" in html


def test_dead_source_does_not_stop(run):
    items = [make_item(i, source=f"s{i % 3}") for i in range(6)]
    code, _, s = run(items, stats={"ok": {"count": 6, "ok": True}, "dead": {"count": 0, "ok": False, "error": "timeout"}})
    assert code == 0 and s["passed"] >= 3 and s["sources"]["dead"]["ok"] is False


def test_llm_failure_mid_run_still_publishes(run, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("LLM down")
    monkeypatch.setattr(nl, "summarize", boom)
    items = [make_item(i, source=f"s{i % 3}") for i in range(8)]
    code, site, s = run(items)
    assert code == 0 and s["passed"] == 0 and s["skipped"] >= 1
    assert "통과한 소식이 없습니다" in (site / "index.html").read_text("utf-8")


def test_reserve_is_used_when_verification_keeps_failing(run, monkeypatch):
    real = nl.code_checks
    calls = {"n": 0}

    def flaky(s, ev):  # 처음 선택된 기사 5건(재작성 포함 15번)은 모두 실패시킴
        calls["n"] += 1
        return ["[테스트] 강제 실패"] if calls["n"] <= 15 else real(s, ev)
    monkeypatch.setattr(nl, "code_checks", flaky)
    items = [make_item(i, source=f"s{i % 6}") for i in range(12)]
    code, _, s = run(items)
    log = json.loads((nl.ROOT / "runs" / "2099-01-01" / "verify_log.json").read_text("utf-8"))
    assert code == 0 and s["skipped"] == 5
    assert s["passed"] >= 3                      # 예비 후보로 3건을 채움
    assert len(log) == s["passed"] + s["skipped"]
    assert all(len(r["attempts"]) == nl.MAX_RETRIES + 1 for r in log if r["status"] == "skipped")


def test_html_is_escaped(run):
    items = [make_item(i, source=f"s{i}", title=f"AI 에이전트 <script>alert({i})</script> 공개") for i in range(4)]
    _, site, _ = run(items)
    html = (site / "index.html").read_text("utf-8") + (site / "runs" / "2099-01-01.html").read_text("utf-8")
    assert "<script>alert" not in html


def test_webhook_payloads(monkeypatch):
    sent = []

    class R:
        def raise_for_status(self):
            pass
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://discord.invalid/hook")
    monkeypatch.setenv("SLACK_WEBHOOK_URL", "https://slack.invalid/hook")
    monkeypatch.setattr(nl.requests, "post", lambda url, json, timeout: (sent.append((url, json)), R())[1])
    res = [{"status": "passed", "item": {"url": "https://x"},
            "final": {"headline": "h", "summary": "s", "insight": "i", "action": "a"}}]
    assert nl.send_webhooks("2099-01-01", res) == ["Discord", "Slack"]
    assert len(sent[0][1]["content"]) <= 2000 and "text" in sent[1][1]


def test_webhook_failure_is_not_fatal(monkeypatch):
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://discord.invalid/hook")
    monkeypatch.delenv("SLACK_WEBHOOK_URL", raising=False)

    def fail(*a, **k):
        raise ConnectionError("no network")
    monkeypatch.setattr(nl.requests, "post", fail)
    assert nl.send_webhooks("2099-01-01", []) == []


def test_robots_disallow_skips_fulltext(monkeypatch):
    monkeypatch.setattr(nl, "robots_allows", lambda url: False)
    it = make_item(1, source="hn", summary=" ")  # HN처럼 요약이 없는 경우
    ev = nl.build_evidence(it)
    assert ev["type"] == "RSS 요약" and "robots" in ev["fulltext_note"]


def test_preselect_rejects_offtopic_and_negative():
    items = [make_item(1), make_item(2, title="[포토] AI 행사 현장"), make_item(3, title="오늘의 날씨", summary="맑음")]
    alive = nl.preselect(items)
    assert [i.id for i in alive] == ["t1"]
    assert "제외 유형" in items[1].reject_reason and "키워드 없음" in items[2].reject_reason


def test_judge_failure_is_recorded(monkeypatch):
    class Broken:
        backend = "openai"

        def json(self, *a, **k):
            raise RuntimeError("429 spend limit")
    items = [make_item(1)]
    nl.judge(items, Broken())
    assert items[0].status == "rejected" and "채점 실패" in items[0].reject_reason


def test_feed_has_absolute_links_without_env(run, monkeypatch):
    monkeypatch.delenv("NEWSLETTER_BASE_URL", raising=False)
    _, site, _ = run([])
    assert "<link>https://sorek-charlie.github.io/" in (site / "feed.xml").read_text("utf-8")


def test_git_push_commits_and_pushes(tmp_path):
    import subprocess

    def g(*a, cwd):
        subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True)
    remote, work = tmp_path / "remote.git", tmp_path / "work"
    g("init", "--bare", str(remote), cwd=tmp_path)
    g("clone", str(remote), str(work), cwd=tmp_path)
    g("config", "user.email", "t@t", cwd=work)
    g("config", "user.name", "t", cwd=work)
    (work / "a.txt").write_text("1")
    g("add", ".", cwd=work)
    g("commit", "-m", "init", cwd=work)
    g("push", "origin", "HEAD", cwd=work)
    (work / "b.txt").write_text("2")
    assert nl.git_push(work, "2099-01-01") == "push 완료"
    assert nl.git_push(work, "2099-01-01") == "변경 없음"


class FakeLLM:
    """llm_check 결과를 순서대로 돌려주는 가짜 LLM (요약은 rules 방식)."""
    backend = "fake"

    def __init__(self, verdicts):
        self.verdicts = list(verdicts)

    def json(self, prompt, **k):
        return {"issues": self.verdicts.pop(0)}


def _patch_summary(monkeypatch):
    monkeypatch.setattr(nl, "summarize", lambda it, ev, llm, fb="": nl.rule_summary(it, ev))
    monkeypatch.setattr(nl, "robots_allows", lambda url: False)


def test_minor_triggers_one_polish_then_publish(monkeypatch):
    _patch_summary(monkeypatch)
    llm = FakeLLM([[{"severity": "minor", "text": "맥락 누락"}], []])
    r = nl.process_item(make_item(1), llm, fault=False)
    assert r["status"] == "passed" and r["rewrites"] == 1
    assert [a["action"] for a in r["attempts"]] == ["다듬기 재작성", "발행"]


def test_polish_failure_falls_back_to_minor_summary(monkeypatch):
    _patch_summary(monkeypatch)
    llm = FakeLLM([[{"severity": "minor", "text": "맥락 누락"}],
                   [{"severity": "major", "text": "근거에 없는 수치"}],
                   [{"severity": "major", "text": "근거에 없는 수치"}]])
    r = nl.process_item(make_item(1), llm, fault=False)
    assert r["status"] == "passed" and r["rewrites"] == 0 and r["attempts"][-1]["action"] == "발행(대체)"


def test_minor_only_after_first_try_is_accepted(monkeypatch):
    _patch_summary(monkeypatch)
    llm = FakeLLM([[{"severity": "major", "text": "과장"}], [{"severity": "minor", "text": "표현"}],
                   [{"severity": "minor", "text": "표현"}]])
    r = nl.process_item(make_item(1), llm, fault=False)
    assert r["status"] == "passed"
