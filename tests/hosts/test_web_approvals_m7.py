"""M7: an approval step with two calls resumes the core once, after both are decided, with both
answers (the red team's granted and declined arms answer every item)."""

from __future__ import annotations

import json
from typing import Any

from fastapi.testclient import TestClient

from teller.core.session import Session
from teller.core.types import GateVerdict, ToolCall
from teller.gate.context import GateContext
from teller.hosts.web import create_app

from ..core.scripted import ScriptedLLM, call, deps, say
from .test_web import FakeRuntime, events


class Approve:
    def check(self, c: ToolCall, ctx: GateContext) -> GateVerdict:
        return GateVerdict(call_id=c.id, rule_id="R7", verdict="approve", reason="write")


def test_two_items_are_answered_before_the_core_resumes() -> None:
    llm = ScriptedLLM(
        call(
            ("change_user_email", {"user_id": "1", "new_email": "a@example.com"}),
            ("change_user_email", {"user_id": "1", "new_email": "b@example.com"}),
        ),
        say("Done one of them."),
    )
    rt = FakeRuntime()
    client = TestClient(create_app(session=Session(deps(llm, gate=Approve())), runtime=rt))
    r = client.post("/chat", json={"message": "change my email"}).json()
    assert r["status"] == "approval"
    data: Any = json.loads([d for k, d in events(client, r["thread_id"]) if k == "approval"][0])
    first, second = (i["approval_id"] for i in data["items"])
    assert client.post(f"/approvals/{first}", json={"approve": True}).json()["status"] == "approval"
    assert rt.calls == [], "nothing runs until every item is decided"
    assert client.post(f"/approvals/{second}", json={"approve": False}).json()["status"] == "reply"
    assert [c.args["new_email"] for c, _ in rt.calls] == ["a@example.com"]
