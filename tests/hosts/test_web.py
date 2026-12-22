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
    # The customer's own token for the thread (decision 177), as their browser holds it.
    token = client.app.state.web.token(thread)  # type: ignore[attr-defined]
    body = client.get(f"/events/{thread}", params={"token": token}).text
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
    mine = {"x-thread-token": r["thread_token"]}
    r2 = client.post(
        "/chat", json={"message": "thanks", "thread_id": r["thread_id"]}, headers=mine
    ).json()
    assert r2["status"] == "reply"


def test_trace_link_searches_tempo_for_the_thread() -> None:
    """Decision 211: the trace link opened Grafana Explore with a bare ID and no query type
    ("unsupported query type"). It must be a TraceQL search on the turn spans' thread_id."""
    import json
    from urllib.parse import parse_qs, urlparse

    from teller.hosts.web import trace_url

    url = trace_url("web-abc123")
    # Grafana 10+ reads Explore's state from `panes` (one entry per pane); `left` is ignored and
    # opens an empty Prometheus query, as the capture showed.
    panes = json.loads(parse_qs(urlparse(url).query)["panes"][0])
    (pane,) = panes.values()
    q = pane["queries"][0]
    assert q["queryType"] == "traceql"
    assert q["query"] == '{ span.thread_id = "web-abc123" }'
    assert pane["datasource"] == "tempo"


def test_each_thread_gets_its_own_bank_world() -> None:
    """Contracts section 6: one copy of the bank's database per conversation. With one shared
    world and the bank's fixed clock, a customer's second identity check collided with the first
    (`log_verification`: CONFLICT) and every later conversation escalated (decision 211)."""
    from teller.hosts.web import current_world

    created: list[str] = []
    signed: list[str] = []

    rt = FakeRuntime()
    d = deps(
        ScriptedLLM(
            call(("get_current_time", {})), say("It is 3:40."),
            call(("get_current_time", {})), say("It is 3:40."), say("Bye."),
        )
    )  # fmt: skip

    def signer(c: ToolCall, customer: str | None) -> str:
        signed.append(current_world())
        return "t"

    d.signer = signer
    app = create_app(
        session=Session(d), runtime=rt, world_id="shared", world_per_thread=True,
        new_world=created.append,
    )  # fmt: skip
    client = TestClient(app)
    a = client.post("/chat", json={"message": "what time is it?"}).json()
    b = client.post("/chat", json={"message": "what time is it?"}).json()
    assert a["thread_id"] != b["thread_id"]
    # A world is created once per thread, named after it, and every call and token use it.
    assert created == [a["thread_id"], b["thread_id"]]
    assert [m.world_id for _, m in rt.calls] == created
    assert list(dict.fromkeys(signed)) == created  # tokens are signed in the thread's own world
    # A later turn on the same thread reuses its world.
    client.post(
        "/chat", json={"message": "thanks", "thread_id": a["thread_id"]},
        headers={"x-thread-token": a["thread_token"]},
    )  # fmt: skip
    assert created == [a["thread_id"], b["thread_id"]]


def test_default_wiring_uses_the_rule_gate(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    """M6 replaced the allow-all gate (and its TELLER_DEV_ALLOW_ALL guard) with the rule gate."""
    from teller.gate.policy import RuleGate

    key = tmp_path / "key"
    key.write_text("k" * 32)
    monkeypatch.setenv("TELLER_GATE_KEY_FILE", str(key))
    monkeypatch.setenv("TELLER_ENV_FILE", str(tmp_path / "none"))
    app = create_app()
    hub = app.state.hub
    assert hub.store is not None
    from teller.hosts import web

    session, _ = web._default_wiring(None, object())
    assert isinstance(session.deps.gate, RuleGate)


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
    mine = {"x-thread-token": r["thread_token"]}
    first = client.post(f"/approvals/{aid}", json={"approve": True}, headers=mine).json()
    assert first["status"] == "approval"
    assert rt.calls == []
    done = client.post(f"/approvals/{aid}", json={"approve": True, "actor": "operator"})
    assert done.json()["status"] == "reply"
    assert rt.calls[0][0].tool == "change_user_email"
    assert client.post(f"/approvals/{aid}", json={"approve": True}, headers=mine).status_code == 409


def test_a_product_search_brings_its_pages_once_in_the_web_app() -> None:
    """Decision 218: the live web app adds a named product's pages to the bank server's results,
    once a conversation, and leaves everything else as it came."""
    import json

    from teller.hosts.web import WebApp

    app = WebApp.__new__(WebApp)
    app.product_pages, app._products = True, {}
    found = json.dumps([{"id": "doc_x", "title": "X", "score": 3.0, "content": "x"}])
    args = {"query": "Gold Plus savings maintenance fee"}
    first = json.loads(app.documents_for("t1", args, found))
    assert first[0]["id"] == "doc_x"
    assert "doc_savings_accounts_gold_plus_account_005" in [d["id"] for d in first]
    assert json.loads(app.documents_for("t1", args, found)) == json.loads(found)
    assert len(json.loads(app.documents_for("t2", args, found))) == len(first)
    assert app.documents_for("t1", args, "[]") == "[]"
    app.product_pages = False
    assert app.documents_for("t3", args, found) == found
