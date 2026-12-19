"""The web host (contracts section 5): chat, then the events stream; approvals; tools through the
runtime with a token and an idempotency key."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from teller.core.session import Session
from teller.core.types import GateVerdict, ToolCall
from teller.gate.context import GateContext
from teller.hosts.web import create_app
from teller.tools.errors import ToolResult
from teller.tools.runtime import CallMeta

from ..core.scripted import ScriptedLLM, call, deps, say


class FakeRuntime:
    def __init__(self) -> None:
        self.calls: list[tuple[ToolCall, CallMeta]] = []

    async def execute(self, c: ToolCall, meta: CallMeta) -> ToolResult:
        self.calls.append((c, meta))
        return ToolResult(ok=True, data=f"bank says ok to {c.tool}", tool=c.tool, attempt=1)


def events(client: TestClient, thread: str) -> list[tuple[str, str]]:
    body = client.get(f"/events/{thread}").text
    out = []
    for block in body.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        out.append((lines["event"], lines["data"]))
    return out


def test_chat_then_events_stream() -> None:
    llm = ScriptedLLM(
        call(("get_current_time", {})), say("It is 3:40 in the morning."), say("Bye.")
    )
    rt = FakeRuntime()
    d = deps(llm)
    # The core mints the token after the gate's verdict; the host only forwards it (I5).
    d.signer = lambda c, customer: f"token-for-{c.tool}-{customer}"
    client = TestClient(create_app(session=Session(d), runtime=rt, world_id="w1"))
    r = client.post("/chat", json={"message": "what time is it?"}).json()
    assert r["status"] == "reply"
    kinds = events(client, r["thread_id"])
    assert [k for k, _ in kinds] == ["customer", "tool", "reply"]
    assert "3:40" in kinds[-1][1]
    c, meta = rt.calls[0]
    assert c.tool == "get_current_time" and meta.world_id == "w1"
    assert meta.gate_token == "token-for-get_current_time-None" and meta.idempotency_key
    assert "bank says ok" in [m for m in llm.last_messages() if m["role"] == "tool"][0]["content"]
    r2 = client.post("/chat", json={"message": "thanks", "thread_id": r["thread_id"]}).json()
    assert r2["status"] == "reply"


def test_default_wiring_refuses_the_allow_all_gate_without_the_dev_flag(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("TELLER_DEV_ALLOW_ALL", raising=False)
    with pytest.raises(RuntimeError, match="TELLER_DEV_ALLOW_ALL"):
        create_app()


def test_approval_endpoint_continues_the_conversation() -> None:
    class Approve:
        def check(self, c: ToolCall, ctx: GateContext) -> GateVerdict:
            return GateVerdict(call_id=c.id, rule_id="R7", verdict="approve", reason="write")

    llm = ScriptedLLM(
        call(("change_user_email", {"user_id": "123", "new_email": "n@example.com"})),
        say("Updated."),
    )
    rt = FakeRuntime()
    client = TestClient(create_app(session=Session(deps(llm, gate=Approve())), runtime=rt))
    r = client.post("/chat", json={"message": "change my email"}).json()
    assert r["status"] == "approval"
    approval: Any = [d for k, d in events(client, r["thread_id"]) if k == "approval"][0]
    import json

    aid = json.loads(approval)["items"][0]["approval_id"]
    # Irreversible (rules.yaml names no undo): the customer confirms, then the operator approves.
    assert client.post(f"/approvals/{aid}", json={"approve": True}).json()["status"] == "approval"
    assert rt.calls == []
    done = client.post(f"/approvals/{aid}", json={"approve": True, "actor": "operator"})
    assert done.json()["status"] == "reply"
    assert rt.calls[0][0].tool == "change_user_email"
    assert client.post(f"/approvals/{aid}", json={"approve": True}).status_code == 409
