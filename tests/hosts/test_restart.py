"""Shared state and restart (plan 06 task 3; WP 5.3; Review Focus 2): the graph's state lives in the
checkpointer, so a new process picks a thread up where it stopped. Killed between a tool call and
its result, the thread re-runs that step with the same idempotency keys, so the bank replays the
first result instead of writing twice. The stack-level proof is tests/compose/restart.sh."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from teller.core.session import Session
from teller.core.types import SessionConfig, ToolCall
from teller.hosts import web
from teller.hosts.web import create_app
from teller.tools.errors import ToolResult
from teller.tools.runtime import CallMeta

from ..core.scripted import RoleLLM, accept, call, multi_deps, planned, respond, say

KEY = b"k" * 32  # the thread-token key both processes share, as the gate key is (decision 177)
WRITE = ("change_user_email", {"user_id": "123", "new_email": "n@example.com"})


def brain() -> RoleLLM:
    """Answers from what the prompt shows, not from a call count, so a fresh process (a new
    scripted model) continues the same conversation."""

    def planner(messages: list[dict[str, Any]]) -> Any:
        if "Email updated." in messages[-1]["content"]:
            return respond("Your email is updated.")
        return planned(("change the email", ["change_user_email"]))

    return RoleLLM(
        defaults={
            "planner": planner,
            "executor": call(WRITE),
            "verifier": accept(),
            "reader": say('{"facts": []}'),
        }
    )


def multi_session(saver: Any) -> Session:
    return Session(multi_deps(brain()), checkpointer=saver, pattern="multi")


def test_thread_survives_a_new_session_between_call_and_result() -> None:
    saver = InMemorySaver()
    first = multi_session(saver)
    step = first.start("change my email to n@example.com", SessionConfig(thread_id="r1"))
    assert step.kind == "tools"
    keys = [c["idempotency_key"] for c in step.payload["calls"]]
    del first  # the process dies here, before the result comes back

    second = multi_session(saver)
    assert second.has_thread("r1") and not second.has_thread("other")
    pending = second.pending("r1")
    assert pending is not None and pending.kind == "tools"
    assert [c["idempotency_key"] for c in pending.payload["calls"]] == keys, "same keys"
    results = [
        {"call_id": c["id"], "content": "Email updated.", "error": False}
        for c in pending.payload["calls"]
    ]
    step = second.resume("r1", results)
    assert step.kind == "reply" and step.payload["text"] == "Your email is updated."
    assert second.pending("r1") is not None and second.pending("r1").kind == "reply"  # type: ignore[union-attr]


class Crash(Exception):
    pass


class Runtime:
    """Records each call; with `crash`, dies right after the bank has run a write."""

    def __init__(self, crash: bool = False) -> None:
        self.crash = crash
        self.calls: list[tuple[str, str | None]] = []

    async def execute(self, c: ToolCall, meta: CallMeta) -> ToolResult:
        self.calls.append((c.tool, meta.idempotency_key))
        if self.crash and c.tool == WRITE[0]:
            raise Crash("killed between the call and its result")
        return ToolResult(ok=True, data="Email updated.", tool=c.tool, attempt=1)


def test_web_host_reruns_the_pending_tools_step_after_a_restart() -> None:
    saver = InMemorySaver()
    before = Runtime(crash=True)
    app1 = create_app(session=multi_session(saver), runtime=before, world_id="w")
    with pytest.raises(Crash):
        TestClient(app1).post("/chat", json={"thread_id": "web-r", "message": "change my email"})
    assert [t for t, _ in before.calls] == [WRITE[0]]

    after = Runtime()
    client = TestClient(create_app(session=multi_session(saver), runtime=after, world_id="w"))
    r = client.post("/threads/web-r/resume").json()
    assert r["status"] == "reply"
    assert after.calls == before.calls, "the same write with the same idempotency key"
    assert client.post("/threads/web-r/resume").status_code == 409, "nothing pending any more"
    assert client.post("/threads/nobody/resume").status_code == 404


def test_a_new_message_after_a_restart_resumes_the_thread() -> None:
    saver = InMemorySaver()
    before = Runtime(crash=True)
    with pytest.raises(Crash):
        TestClient(create_app(session=multi_session(saver), runtime=before, thread_key=KEY)).post(
            "/chat", json={"thread_id": "web-m", "message": "change my email"}
        )
    after = Runtime()
    client = TestClient(create_app(session=multi_session(saver), runtime=after, thread_key=KEY))
    # The thread outlived the process, so only its own customer may continue it (decision 177).
    stranger = client.post("/chat", json={"thread_id": "web-m", "message": "hello?"})
    assert stranger.status_code == 403 and after.calls == []
    mine = {"x-thread-token": web.thread_token(KEY, "web-m")}
    r = client.post("/chat", json={"thread_id": "web-m", "message": "hello?"}, headers=mine).json()
    assert r["status"] == "reply"
    assert after.calls == before.calls, "recovered first, not started again"
    log = multi_session(saver).state("web-m")["log"]
    assert [m["content"] for m in log if m["role"] == "user"] == ["change my email", "hello?"]


def test_checkpointer_uses_the_graph_schema(monkeypatch: pytest.MonkeyPatch) -> None:
    from langgraph.checkpoint.postgres import PostgresSaver

    executed: list[str] = []
    pools: list[dict[str, Any]] = []

    class Conn:
        def __enter__(self) -> Conn:
            return self

        def __exit__(self, *a: Any) -> None:
            pass

        def execute(self, sql: str) -> None:
            executed.append(sql)

    def connect(dsn: str, autocommit: bool) -> Conn:
        assert autocommit
        return Conn()

    def pool(dsn: str, **kw: Any) -> object:
        pools.append({"dsn": dsn, **kw})
        return object()

    monkeypatch.setattr(PostgresSaver, "setup", lambda self: None)
    saver = web.checkpointer("postgresql://x", connect=connect, pool=pool)
    assert isinstance(saver, PostgresSaver)
    assert "CREATE SCHEMA IF NOT EXISTS graph" in executed[0]
    assert pools[0]["kwargs"]["options"] == "-c search_path=graph"
    assert pools[0]["kwargs"]["autocommit"] is True
