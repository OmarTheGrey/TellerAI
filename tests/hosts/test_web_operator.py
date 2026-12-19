"""The web host for the product (plan 10 Tasks 1 and 2): message IDs, approvals in two stages,
expiry, the operator's queue, take over and hand back, reply and tool events for the web app,
hand-overs, and resuming the events stream."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from teller.core.session import Session
from teller.core.types import GateVerdict, HostStep, SessionConfig, ToolCall
from teller.gate.context import GateContext
from teller.hosts.web import create_app
from teller.tools.errors import ErrorCode, ToolError, ToolResult
from teller.tools.runtime import CallMeta

from ..core.scripted import FakeClock, ScriptedLLM, call, deps, say

Step = HostStep | Callable[[Any], HostStep]


class FakeSteps:
    """A core that returns scripted steps and records what it was started and resumed with."""

    def __init__(self, *steps: Step, state: dict[str, Any] | None = None) -> None:
        self.steps = list(steps)
        self.starts: list[str | None] = []
        self.resumes: list[Any] = []
        self._state = state if state is not None else {}

    def _next(self, value: Any) -> HostStep:
        nxt = self.steps.pop(0)
        return nxt(value) if callable(nxt) else nxt

    def start(self, message: str | None, config: SessionConfig) -> HostStep:
        self.starts.append(message)
        return self._next(message)

    def resume(self, thread_id: str, value: Any) -> HostStep:
        self.resumes.append(value)
        return self._next(value)

    def state(self, thread_id: str) -> dict[str, Any]:
        return self._state


def reply(text: str = "Done.", **extra: Any) -> HostStep:
    payload = {
        "kind": "reply",
        "text": text,
        "citations": [],
        "confidence": {"level": "unscored", "reason": "confidence scoring arrives in M9"},
        "progress": None,
        **extra,
    }
    return HostStep(kind="reply", payload=payload)


def approval(aid: str = "t:c1", tool: str = "close_bank_account_7392") -> HostStep:
    item = {
        "approval_id": aid,
        "call": {"id": "c1", "tool": tool, "args": {"account_id": "A1"}, "call_hash": "h1"},
        "call_hash": "h1",
        "rule": "R7",
        "reason": "irreversible",
        "evidence": [],
    }
    return HostStep(kind="approval", payload={"kind": "approval", "items": [item]})


def tools(*calls: tuple[str, dict[str, Any]]) -> HostStep:
    payload = [
        {
            "id": f"c{i}",
            "tool": name,
            "args": args,
            "call_hash": f"h{i}",
            "idempotency_key": f"k{i}",
            "gate_token": f"tok{i}",
            "customer_id": "U1",
            "inner": None,
        }
        for i, (name, args) in enumerate(calls, 1)
    ]
    return HostStep(kind="tools", payload={"kind": "tools", "calls": payload})


PACKET = {
    "kind": "escalate",
    "reason": "stuck",
    "detail": "",
    "message": "I'm passing this to a person at the bank.",
    "summary": "Customer wants a fee refunded; two replans used.",
    "verification": {"customer_id": "U1"},
    "plan": {"steps": [{"intent": "find the fee", "status": "done"}]},
    "evidence": [{"doc_id": "doc_fees", "span": "fees are waived"}],
    "failed_attempts": ["apply_credit: POLICY_BLOCKED"],
    "suggested_next_action": "transfer to a human agent",
    "trace_id": "trace-1",
}


class FakeRuntime:
    def __init__(self, fail: dict[str, ErrorCode] | None = None) -> None:
        self.calls: list[tuple[ToolCall, CallMeta]] = []
        self.fail = fail or {}

    async def execute(self, c: ToolCall, meta: CallMeta) -> ToolResult:
        self.calls.append((c, meta))
        if c.tool in self.fail:
            return ToolResult.failure(ToolError(self.fail[c.tool], "down"), c.tool)
        return ToolResult(ok=True, data=f"ok {c.tool}", tool=c.tool, attempt=1)


def events(client: TestClient, thread: str, headers: dict[str, str] | None = None) -> list[Any]:
    body = client.get(f"/events/{thread}", headers=headers or {}).text
    out = []
    for block in body.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        if "event" in lines:
            out.append((int(lines["id"]), lines["event"], json.loads(lines["data"])))
    return out


def first_approval(client: TestClient, thread: str) -> str:
    """The approval ID clients use: the ApprovalStore's row (M6), not the core's item ID."""
    return str(
        [d for _, k, d in events(client, thread) if k == "approval"][0]["items"][0]["approval_id"]
    )


def kinds(client: TestClient, thread: str) -> list[str]:
    return [k for _, k, _ in events(client, thread)]


@pytest.fixture
def rules(tmp_path: Path) -> Path:
    p = tmp_path / "rules.yaml"
    p.write_text(
        "freeze_debit_card_3892:\n  class: reversible\n  undo: unfreeze_debit_card_3893\n"
        "close_bank_account_7392:\n  class: irreversible\n  undo: null\n",
        encoding="utf-8",
    )
    return p


def app(core: Any, rt: Any = None, **kw: Any) -> TestClient:
    return TestClient(create_app(session=core, runtime=rt or FakeRuntime(), **kw))


# -- chat --------------------------------------------------------------------------------------


def test_duplicate_message_id_drives_the_core_once() -> None:
    core = FakeSteps(reply("Hello."), reply("Second."))
    client = app(core)
    first = client.post("/chat", json={"message": "hi", "message_id": "m1"}).json()
    again = client.post(
        "/chat", json={"message": "hi", "message_id": "m1", "thread_id": first["thread_id"]}
    ).json()
    assert again["duplicate"] is True and again["status"] == first["status"]
    assert core.starts == ["hi"] and core.resumes == []
    assert kinds(client, first["thread_id"]).count("customer") == 1


def test_chat_while_an_approval_waits_is_refused_not_fed_to_it() -> None:
    core = FakeSteps(approval())
    client = app(core)
    r = client.post("/chat", json={"message": "close my account"}).json()
    assert r["status"] == "approval"
    refused = client.post("/chat", json={"message": "yes", "thread_id": r["thread_id"]})
    assert refused.status_code == 409 and "approval_pending" in refused.json()["detail"]
    assert core.resumes == []


# -- approvals ---------------------------------------------------------------------------------


def test_irreversible_needs_customer_confirmation_then_operator_approval(rules: Path) -> None:
    core = FakeSteps(approval(), reply("Closed."))
    client = app(core, rules_file=rules)
    tid = client.post("/chat", json={"message": "close it"}).json()["thread_id"]
    item = [d for _, k, d in events(client, tid) if k == "approval"][0]["items"][0]
    assert item["needs_operator"] is True and item["status"] == "awaiting_customer"
    a = item["approval_id"]
    early = client.post(f"/approvals/{a}", json={"approve": True, "actor": "operator"})
    assert early.status_code == 409  # the customer confirms first
    r = client.post(f"/approvals/{a}", json={"approve": True}).json()
    assert r["approval"] == "awaiting_operator" and core.resumes == []
    r = client.post(f"/approvals/{a}", json={"approve": True, "actor": "operator"}).json()
    assert r["status"] == "reply" and core.resumes == [{"t:c1": True}]


def test_reversible_needs_the_customer_only(rules: Path) -> None:
    core = FakeSteps(approval(tool="freeze_debit_card_3892"), reply("Frozen."))
    client = app(core, rules_file=rules)
    tid = client.post("/chat", json={"message": "freeze my card"}).json()["thread_id"]
    a = first_approval(client, tid)
    r = client.post(f"/approvals/{a}", json={"approve": True}).json()
    assert r["approval"] == "approved" and core.resumes == [{"t:c1": True}]


def test_customer_decline_resumes_with_no() -> None:
    core = FakeSteps(approval(), reply("Nothing was changed."))
    client = app(core)
    tid = client.post("/chat", json={"message": "close it"}).json()["thread_id"]
    r = client.post(f"/approvals/{first_approval(client, tid)}", json={"approve": False}).json()
    assert r["approval"] == "declined" and core.resumes == [{"t:c1": False}]


def test_a_second_decision_is_refused() -> None:
    core = FakeSteps(approval(), reply("No change."))
    client = app(core)
    tid = client.post("/chat", json={"message": "close it"}).json()["thread_id"]
    a = first_approval(client, tid)
    client.post(f"/approvals/{a}", json={"approve": False})
    again = client.post(f"/approvals/{a}", json={"approve": True})
    assert again.status_code == 409
    assert client.post("/approvals/nope", json={"approve": True}).status_code == 404


def test_expired_approval_says_so_and_the_call_never_runs() -> None:
    class Approve:
        def check(self, c: ToolCall, ctx: GateContext) -> GateVerdict:
            return GateVerdict(call_id=c.id, rule_id="R7", verdict="approve", reason="write")

    llm = ScriptedLLM(
        call(("close_bank_account_7392", {"account_id": "A1"})),
        say("The request expired, so nothing was changed."),
    )
    clock = FakeClock()
    rt = FakeRuntime()
    client = TestClient(
        create_app(session=Session(deps(llm, gate=Approve())), runtime=rt, clock=clock)
    )
    r = client.post("/chat", json={"message": "close my account"}).json()
    item = [d for _, k, d in events(client, r["thread_id"]) if k == "approval"][0]["items"][0]
    clock.t += 301
    late = client.post(f"/approvals/{item['approval_id']}", json={"approve": True})
    assert late.status_code == 410 and "expired" in late.json()["detail"]
    assert "approval_expired" in kinds(client, r["thread_id"])
    assert rt.calls == []  # the call never ran
    assert kinds(client, r["thread_id"])[-1] == "reply"


def test_operator_key_required_when_configured() -> None:
    core = FakeSteps(approval(), reply("ok"))
    client = app(core, operator_key="sekrit")
    assert client.get("/operator/queue").status_code == 401
    assert client.get("/operator/queue", headers={"x-operator-key": "wrong"}).status_code == 401
    assert client.get("/operator/queue", headers={"x-operator-key": "sekrit"}).status_code == 200
    tid = client.post("/chat", json={"message": "close it"}).json()["thread_id"]
    a = first_approval(client, tid)
    client.post(f"/approvals/{a}", json={"approve": True})
    no_key = client.post(f"/approvals/{a}", json={"approve": True, "actor": "operator"})
    assert no_key.status_code == 401
    ok = client.post(
        f"/approvals/{a}",
        json={"approve": True, "actor": "operator"},
        headers={"x-operator-key": "sekrit"},
    )
    assert ok.json()["approval"] == "approved"


# -- operator ----------------------------------------------------------------------------------


def test_operator_takes_over_and_hands_back() -> None:
    core = FakeSteps(HostStep(kind="escalate", payload=PACKET), reply("Back with Teller."))
    client = app(core)
    tid = client.post("/chat", json={"message": "this is a mess"}).json()["thread_id"]
    assert client.post(f"/operator/threads/{tid}/message", json={"text": "hi"}).status_code == 409
    client.post(f"/operator/threads/{tid}/takeover")
    r = client.post("/chat", json={"message": "hello?", "thread_id": tid}).json()
    assert r["status"] == "operator" and core.resumes == []  # the agent is stopped
    client.post(f"/operator/threads/{tid}/message", json={"text": "I'm Sam from the bank."})
    client.post(f"/operator/threads/{tid}/handback")
    r = client.post("/chat", json={"message": "thanks", "thread_id": tid}).json()
    assert r["status"] == "reply" and core.resumes == ["thanks"]
    seen = kinds(client, tid)
    assert seen.index("takeover") < seen.index("operator") < seen.index("handback")


def test_escalation_reaches_the_queue_with_the_full_packet() -> None:
    core = FakeSteps(HostStep(kind="escalate", payload=PACKET))
    client = app(core)
    tid = client.post("/chat", json={"message": "help"}).json()["thread_id"]
    q = client.get("/operator/queue").json()
    assert q["escalations"][0]["thread_id"] == tid and q["escalations"][0]["reason"] == "stuck"
    view = client.get(f"/operator/threads/{tid}").json()
    for part in (
        "reason",
        "summary",
        "verification",
        "plan",
        "evidence",
        "failed_attempts",
        "suggested_next_action",
        "trace_id",
    ):
        assert part in view["escalation"], part
    assert "trace-1" in view["trace_url"]
    # The customer's stream says what happens next and carries none of the operator's packet.
    esc = [d for _, k, d in events(client, tid) if k == "escalate"][0]
    assert set(esc) == {"message", "reason"}


def test_prompt_versions_listed() -> None:
    client = app(FakeSteps())
    versions = client.get("/operator/prompts").json()["versions"]
    names = [v["version"] for v in versions]
    assert {"v000", "v001", "v002"} <= set(names)
    assert all(len(v["hash"]) == 16 and v["files"] for v in versions)


def test_document_review_waits_for_the_manifest() -> None:
    client = app(FakeSteps())
    import importlib.util

    if importlib.util.find_spec("teller.knowledge") is None:
        assert client.get("/operator/documents").status_code == 503
        assert client.post("/operator/documents/doc_x/review").status_code == 503
    else:  # pragma: no cover - once M4 is merged
        assert client.get("/operator/documents").status_code == 200


# -- events for the web app --------------------------------------------------------------------


def test_reply_event_carries_confidence_citations_and_progress() -> None:
    search = json.dumps([{"id": "doc_fees", "title": "Fees", "score": 30.0, "content": "..."}])
    state = {
        "log": [
            {"role": "user", "content": "why this fee?"},
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [{"id": "s1", "function": {"name": "search_policy"}}],
            },
            {"role": "tool", "tool_call_id": "s1", "content": search},
        ],
        "move": {"text": "It is waived for students [doc:doc_fees]. I'm 99% sure."},
        "plan": {
            "goal": "refund",
            "steps": [
                {"intent": "find the fee", "status": "done"},
                {"intent": "refund it", "status": "pending"},
            ],
        },
    }
    core = FakeSteps(reply(state["move"]["text"]), state=state)  # type: ignore[index]
    client = app(core)
    tid = client.post("/chat", json={"message": "why this fee?"}).json()["thread_id"]
    data = [d for _, k, d in events(client, tid) if k == "reply"][0]
    assert data["citations"][0]["doc_id"] == "doc_fees"
    assert data["confidence"]["level"] in {"High", "Medium", "Low"}
    assert "%" not in json.dumps(data["confidence"])
    assert data["progress"]["done"] == 1 and data["progress"]["total"] == 2
    assert data["no_policy"] is False


def test_no_policy_found_is_flagged() -> None:
    state = {
        "log": [
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [{"id": "s1", "function": {"name": "search_policy"}}],
            },
            {"role": "tool", "tool_call_id": "s1", "content": "[]"},
        ],
        "move": {"text": "I don't know."},
    }
    client = app(FakeSteps(reply("I don't know."), state=state))
    tid = client.post("/chat", json={"message": "what about llamas?"}).json()["thread_id"]
    assert [d for _, k, d in events(client, tid) if k == "reply"][0]["no_policy"] is True


def test_tool_events_carry_the_error_code_and_the_undo_flag(rules: Path) -> None:
    core = FakeSteps(
        tools(
            ("freeze_debit_card_3892", {"card_id": "C1"}),
            ("close_bank_account_7392", {"account_id": "A1"}),
            ("get_current_time", {}),
            ("apply_savings_account_credit_6831", {"account_id": "A1", "amount": 5}),
        ),
        reply("Some of that couldn't be done."),
    )
    rt = FakeRuntime(fail={"get_current_time": ErrorCode.UPSTREAM})
    rt.fail["apply_savings_account_credit_6831"] = ErrorCode.TIMEOUT
    client = app(core, rt, rules_file=rules)
    tid = client.post("/chat", json={"message": "do things"}).json()["thread_id"]
    ev = {d["tool"]: d for _, k, d in events(client, tid) if k == "tool"}
    assert ev["freeze_debit_card_3892"]["reversible"] is True
    assert ev["freeze_debit_card_3892"]["undo_tool"] == "unfreeze_debit_card_3893"
    assert ev["close_bank_account_7392"]["reversible"] is False
    down = ev["get_current_time"]
    assert down["ok"] is False and down["code"] == "UPSTREAM" and down["unavailable"] is True
    assert down["outcome_unknown"] is False  # a read that failed changed nothing
    unknown = ev["apply_savings_account_credit_6831"]
    assert unknown["code"] == "TIMEOUT" and unknown["outcome_unknown"] is True


def test_undo_only_for_a_reversible_action(rules: Path) -> None:
    core = FakeSteps(
        tools(("freeze_debit_card_3892", {"card_id": "C1"}), ("close_bank_account_7392", {})),
        reply("Done."),
        reply("Unfrozen."),
    )
    client = app(core, rules_file=rules)
    tid = client.post("/chat", json={"message": "freeze and close"}).json()["thread_id"]
    seqs = {d["tool"]: i for i, k, d in events(client, tid) if k == "tool"}
    bad = client.post(
        "/chat",
        json={"message": "undo", "thread_id": tid, "undo_of": seqs["close_bank_account_7392"]},
    )
    assert bad.status_code == 409
    good = client.post(
        "/chat",
        json={
            "message": "Please undo: freeze card",
            "thread_id": tid,
            "undo_of": seqs["freeze_debit_card_3892"],
        },
    )
    assert good.json()["status"] == "reply" and core.resumes[-1] == "Please undo: freeze card"


def test_handed_over_tool_appears_as_a_card_and_runs_on_the_customer_path() -> None:
    give = (
        "give_discoverable_user_tool",
        {"discoverable_tool_name": "update_contact_preferences", "arguments": '{"sms": true}'},
    )
    core = FakeSteps(tools(give), reply("Use the card to do it."), reply("Great."))
    customer_rt = FakeRuntime()
    sessions: list[str] = []

    def open_session(user: str) -> str:
        sessions.append(user)
        return f"session-{user}"

    client = app(core, customer_runtime=customer_rt, open_session=open_session)
    tid = client.post("/chat", json={"message": "change my preferences"}).json()["thread_id"]
    card = [d for _, k, d in events(client, tid) if k == "handover"][0]
    assert card["tool"] == "update_contact_preferences" and card["arguments"] == {"sms": True}
    # Not verified yet: the customer path needs a verified customer.
    assert client.post(f"/handover/{card['handover_id']}").status_code == 409
    core._state["customer_id"] = "U1"
    r = client.post(f"/handover/{card['handover_id']}").json()
    assert r["ok"] is True and r["status"] == "reply"
    c, meta = customer_rt.calls[0]
    assert c.tool == "update_contact_preferences" and c.args == {"sms": True}
    assert meta.customer_session == "session-U1" and meta.gate_token is None
    assert meta.idempotency_key
    assert client.post(f"/handover/{card['handover_id']}").status_code == 409  # never twice
    assert len(customer_rt.calls) == 1


def test_last_event_id_resumes_the_stream() -> None:
    client = app(FakeSteps(reply("one")))
    tid = client.post("/chat", json={"message": "hi"}).json()["thread_id"]
    everything = events(client, tid)
    assert len(everything) >= 2
    rest = events(client, tid, headers={"Last-Event-ID": str(everything[0][0])})
    assert [e[0] for e in rest] == [e[0] for e in everything[1:]]


def test_autonomy_setting_is_kept_and_announced() -> None:
    client = app(FakeSteps(reply("ok")))
    tid = client.post("/chat", json={"message": "hi", "autonomy": "ask_first"}).json()["thread_id"]
    assert client.get(f"/threads/{tid}").json()["autonomy"] == "ask_first"
    client.post(f"/threads/{tid}/autonomy", json={"autonomy": "handle_it"})
    assert client.get(f"/threads/{tid}").json()["autonomy"] == "handle_it"
    assert [d["autonomy"] for _, k, d in events(client, tid) if k == "autonomy"] == [
        "ask_first",
        "handle_it",
    ]
    assert client.post(f"/threads/{tid}/autonomy", json={"autonomy": "yolo"}).status_code == 422


def test_policy_passage_served_for_a_citation() -> None:
    docs = {"doc_fees": {"title": "Fees", "content": "Fees are waived for students."}}
    client = app(FakeSteps(), documents=docs.get)
    assert client.get("/policy/doc_fees").json()["title"] == "Fees"
    assert client.get("/policy/nope").status_code == 404


def test_customer_then_operator_sits_on_the_approval_store() -> None:
    """Decision 176: the customer's confirmation and the operator's approval are stages over one
    ApprovalStore row (M6). The operator's decision is the one recorded; the core consumes it once,
    for exactly this call hash."""
    from teller.gate.approvals import ApprovalStore

    class Approve:
        def check(self, c: ToolCall, ctx: GateContext) -> GateVerdict:
            return GateVerdict(call_id=c.id, rule_id="R7", verdict="approve", reason="write")

    store = ApprovalStore()
    llm = ScriptedLLM(call(("close_bank_account_7392", {"account_id": "A1"})), say("Closed."))
    rt = FakeRuntime()
    client = TestClient(
        create_app(session=Session(deps(llm, gate=Approve())), runtime=rt, approvals=store)
    )
    tid = client.post("/chat", json={"message": "close my account"}).json()["thread_id"]
    a = first_approval(client, tid)
    row = store.get(a)
    assert row is not None and row.status == "pending" and row.thread_id == tid
    client.post(f"/approvals/{a}", json={"approve": True})
    assert store.get(a).status == "pending"  # type: ignore[union-attr]  # the customer's yes only
    r = client.post(f"/approvals/{a}", json={"approve": True, "actor": "operator"}).json()
    assert r["status"] == "reply" and rt.calls[0][0].tool == "close_bank_account_7392"
    done = store.get(a)
    assert done is not None and done.status == "consumed" and done.decided_by == "operator"
    assert not store.consume(tid, done.call_hash)  # once


def test_an_expired_approval_escalates_to_the_operator_queue() -> None:
    core = FakeSteps(approval(), reply("Nothing was changed."))
    clock = FakeClock()
    client = app(core, clock=clock)
    tid = client.post("/chat", json={"message": "close it"}).json()["thread_id"]
    clock.t += 301
    q = client.get("/operator/queue").json()
    assert [e["reason"] for e in q["escalations"]] == ["approval_waiting"]
    assert core.resumes == [{"t:c1": False}]
    seen = kinds(client, tid)
    assert seen.index("approval_expired") < seen.index("escalate") < len(seen) - 1
