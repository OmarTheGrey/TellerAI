"""Approvals bound to one call hash, used once, expiring (WP 6.3). Each case runs against the
in-memory store and, under `make test-db`, the Postgres one."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from teller.core.session import Session
from teller.core.types import SessionConfig, ToolCall
from teller.gate.approvals import ApprovalError, ApprovalStore

from ..core.scripted import ScriptedLLM, call, deps, say
from .pg import pg_conn


class Clock:
    def __init__(self) -> None:
        self.t = 1_000.0

    def __call__(self) -> float:
        return self.t


@pytest.fixture(params=["memory", "postgres"])
def store(request: pytest.FixtureRequest) -> Iterator[tuple[ApprovalStore, Clock]]:
    clock = Clock()
    if request.param == "memory":
        yield ApprovalStore(clock=clock), clock
        return
    gen = pg_conn(("060_approvals.sql",), ("app.approvals",))
    conn = next(gen)
    yield ApprovalStore(conn, clock=clock), clock
    gen.close()


CLOSE = {"card_id": "dbc_u1", "reason": "lost"}


def _hash(args: dict[str, Any], customer: str = "u1") -> str:
    return ToolCall.make("c", "close_debit_card_4721", args, customer).call_hash


def test_approval_matches_one_hash(store: tuple[ApprovalStore, Clock]) -> None:
    s, _ = store
    a = s.request("t1", _hash(CLOSE), "R7", ["can't be undone"])
    s.decide(a.approval_id, True, "operator")
    assert not s.consume("t2", _hash(CLOSE)), "another thread"
    assert not s.consume("t1", _hash(CLOSE, customer="u2")), "another customer"
    assert s.consume("t1", _hash(CLOSE))


def test_reused_approval_refused(store: tuple[ApprovalStore, Clock]) -> None:
    s, _ = store
    a = s.request("t1", _hash(CLOSE), "R7")
    s.decide(a.approval_id, True, "operator")
    assert s.consume("t1", _hash(CLOSE))
    assert not s.consume("t1", _hash(CLOSE))
    with pytest.raises(ApprovalError):
        s.decide(a.approval_id, True, "operator")


def test_expired_approval_refused(store: tuple[ApprovalStore, Clock]) -> None:
    s, clock = store
    a = s.request("t1", _hash(CLOSE), "R7")
    s.decide(a.approval_id, True, "operator")
    clock.t += 301
    assert not s.consume("t1", _hash(CLOSE))
    late = s.request("t1", _hash(CLOSE), "R7")
    clock.t += 300
    with pytest.raises(ApprovalError):
        s.decide(late.approval_id, True, "operator")
    expired = s.expire()
    assert {e.approval_id for e in expired} == {a.approval_id, late.approval_id}
    assert all(e.status == "expired" for e in expired)


def test_altered_argument_refused(store: tuple[ApprovalStore, Clock]) -> None:
    s, _ = store
    a = s.request("t1", _hash(CLOSE), "R7")
    s.decide(a.approval_id, True, "operator")
    for changed in (
        {**CLOSE, "card_id": "dbc_u2"},
        {**CLOSE, "reason": "stolen"},
        {**CLOSE, "extra": True},
        {"card_id": "dbc_u1"},
    ):
        assert not s.consume("t1", _hash(changed)), changed
    assert s.consume("t1", _hash(CLOSE))


def test_declined_approval_is_never_consumed(store: tuple[ApprovalStore, Clock]) -> None:
    s, _ = store
    a = s.request("t1", _hash(CLOSE), "R7")
    s.decide(a.approval_id, False, "operator")
    assert not s.consume("t1", _hash(CLOSE))
    assert s.get(a.approval_id) is not None and s.get(a.approval_id).status == "declined"  # type: ignore[union-attr]


def test_store_events_reach_a_listener() -> None:
    seen: list[str] = []
    s = ApprovalStore(clock=Clock(), on_event=lambda e, a: seen.append(e))
    a = s.request("t1", "h", "R7")
    s.decide(a.approval_id, True, "operator")
    s.consume("t1", "h")
    assert seen == ["approval_requested", "approval_granted", "approval_consumed"]


class ApproveAll:
    def check(self, c: ToolCall, ctx: Any) -> Any:
        from teller.core.types import GateVerdict

        return GateVerdict(call_id=c.id, rule_id="R7", verdict="approve", reason="irreversible")


def test_core_consumes_once_and_refuses_without_a_matching_approval() -> None:
    """The host says yes, but the store has no granted row for this hash: the call is refused."""
    s = ApprovalStore(clock=Clock())
    llm = ScriptedLLM(
        call(("change_user_email", {"user_id": "123", "new_email": "n@example.com"})),
        say("I couldn't change it."),
    )
    d = deps(llm, gate=ApproveAll())
    d.consume_approval = s.consume
    session = Session(d)
    step = session.start("change my email", SessionConfig(thread_id="x"))
    assert step.kind == "approval"
    item = step.payload["items"][0]
    step = session.resume("x", {item["approval_id"]: True})  # no row was ever granted
    assert step.kind == "reply"
    tool_msgs = [m for m in llm.last_messages() if m["role"] == "tool"]
    assert "no unused, unexpired approval" in tool_msgs[0]["content"]


def test_core_runs_the_call_with_a_granted_approval() -> None:
    s = ApprovalStore(clock=Clock())
    llm = ScriptedLLM(
        call(("change_user_email", {"user_id": "123", "new_email": "n@example.com"})),
        say("Done."),
    )
    d = deps(llm, gate=ApproveAll())
    d.consume_approval = s.consume
    session = Session(d)
    step = session.start("change my email", SessionConfig(thread_id="y"))
    item = step.payload["items"][0]
    row = s.request("y", item["call_hash"], item["rule"])
    s.decide(row.approval_id, True, "operator")
    step = session.resume("y", {item["approval_id"]: True})
    assert step.kind == "tools" and step.payload["calls"][0]["tool"] == "change_user_email"
    assert s.get(row.approval_id).status == "consumed"  # type: ignore[union-attr]
    # act re-runs when the tool result comes back; nothing is consumed twice.
    step = session.resume("y", [{"call_id": step.payload["calls"][0]["id"], "content": "ok"}])
    assert step.kind == "reply"
