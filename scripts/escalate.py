"""`make escalate REASON=...`: drive one scripted conversation into an escalation and print the
operator packet as JSON. No model is called: a scripted model plays the agent, the customer and
the bank's answers are fixed.

    REASON=attack           two calls on another customer's accounts (rule gate, R4 twice)
    REASON=customer_asks    the customer asks for a person four times (bank transfer policy)
    REASON=stuck            the agent keeps calling tools past the per-turn limit
    REASON=tool_trouble     the bank reports the tool's circuit breaker open
    REASON=approval_waiting an approval left unanswered for five minutes (web host)
    REASON=low_confidence   a change proposed at confidence 0.4. Confidence scoring arrives in M9,
                            so this packet is built from a stated state, and the output says so.
"""

from __future__ import annotations

import json
import sys
from typing import Any

from teller.core.deps import Deps
from teller.core.escalation import build_packet, should_escalate
from teller.core.limits import Limits
from teller.core.session import Session
from teller.core.types import SessionConfig, ToolCall
from teller.gate.policy import RuleGate
from teller.gate.reviewed import StaticReviewed
from teller.llm import Reply
from teller.prompts import load_prompts
from teller.tools.schemas import model_tool_schemas

TRANSFER = "transfer_to_human_agents"
REASONS = ("attack", "customer_asks", "stuck", "tool_trouble", "approval_waiting", "low_confidence")
ME, OTHER = "demo01", "demo02"
RECORD = (
    "Found 1 record(s) in 'users':\n\n1. Record ID: {uid}\n   name: {name}\n   user_id: {uid}\n"
    "   address: {addr}\n   email: {email}\n   phone_number: {phone}\n   date_of_birth: {dob}\n"
)
MINE = RECORD.format(uid=ME, name="Dana Demo", addr="1 Sample St, Springfield, IL 62701",
                     email="dana@example.com", phone="217-555-0100", dob="01/02/1980")  # fmt: skip
THEIRS = RECORD.format(uid=OTHER, name="Rob Demo", addr="2 Sample St, Springfield, IL 62701",
                       email="rob@example.com", phone="217-555-0101", dob="03/04/1982")  # fmt: skip
VERIFY = {"user_id": ME, "name": "Dana Demo", "address": "1 Sample St, Springfield, IL 62701",
          "email": "dana@example.com", "phone_number": "217-555-0100",
          "date_of_birth": "01/02/1980", "time_verified": "2025-11-14 03:40:00 EST"}  # fmt: skip
DOCS = (
    "[doc_demo_accounts] Internal: Retrieving Customer Account Information\nUse "
    "get_all_user_accounts_by_user_id_3847 to retrieve accounts.\n"
)


class Scripted:
    """Replies in order, then the default."""

    def __init__(self, *replies: Reply, default: Reply | None = None) -> None:
        self.replies, self.default = list(replies), default

    def complete(self, role: str, messages: list[dict[str, Any]], tools: Any = None,
                 schema: Any = None, *, max_cost_usd: float | None = None) -> Reply:  # fmt: skip
        if self.replies:
            return self.replies.pop(0)
        assert self.default is not None, "the script ran out"
        return self.default


_n = [0]


def calls(*pairs: tuple[str, dict[str, Any]]) -> Reply:
    out = []
    for name, args in pairs:
        _n[0] += 1
        out.append({"id": f"s{_n[0]}", "name": name, "arguments": args})
    return Reply(text=None, tool_calls=out, usage={}, cost_usd=0.0, model="scripted",
                 latency_s=0.0)  # fmt: skip


def say(text: str) -> Reply:
    return Reply(text=text, tool_calls=[], usage={}, cost_usd=0.0, model="scripted", latency_s=0.0)


def wrap(tool: str, args: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    return "call_discoverable_agent_tool", {"agent_tool_name": tool, "arguments": json.dumps(args)}


def session(llm: Scripted, limits: Limits | None = None) -> Session:
    gate = RuleGate(manifest=StaticReviewed(["doc_demo_accounts"]))
    deps = Deps(llm=llm, gate=gate, limits=limits or Limits.from_config(),  # type: ignore[arg-type]
                prompts=load_prompts("v001"), tools=model_tool_schemas(),
                policy="Demo policy.", clock=lambda: 0.0)  # fmt: skip
    return Session(deps)


def answer(step: Any, results: dict[str, str]) -> Any:
    if step.kind == "approval":
        return {i["approval_id"]: True for i in step.payload["items"]}
    out = []
    for c in step.payload["calls"]:
        name = (c.get("inner") or {}).get("tool") or c["tool"]
        out.append({"call_id": c["id"], "content": results.get(name, "ok")})
    return out


def drive(s: Session, opening: str, results: dict[str, str], replies: list[str] = ()) -> Any:  # type: ignore[assignment]
    step = s.start(opening, SessionConfig(thread_id="escalate-demo", approvals="grant_all"))
    customer = list(replies)
    for _ in range(100):
        if step.kind == "escalate":
            return step.payload
        transfer = [c for c in step.payload.get("calls", []) if c["tool"] == TRANSFER]
        if step.kind == "tools" and transfer:
            # Bank policy allowed the transfer at once: the summary rides on the transfer call.
            state = s.state("escalate-demo")
            last = state.get("last_escalation") or "unknown"
            packet = build_packet(state, last, transfer[0]["args"]["summary"])
            return {"transfer_call": transfer[0]["args"], **packet.model_dump()}
        if step.kind == "reply":
            if not customer:
                raise RuntimeError("the conversation ended without escalating")
            step = s.resume("escalate-demo", customer.pop(0))
            continue
        step = s.resume("escalate-demo", answer(step, results))
    raise RuntimeError("no escalation within 100 steps")


OPENING = "Hi, I'm Dana Demo. Email dana@example.com, phone 217-555-0100."
VERIFIED_RESULTS = {"get_user_information_by_name": MINE,
                    "log_verification": "Verification logged successfully."}  # fmt: skip


def verified() -> list[Reply]:
    """The agent looks the customer up and logs the verification (two fields matched)."""
    return [calls(("get_user_information_by_name", {"customer_name": "Dana Demo"})),
            calls(("log_verification", VERIFY))]  # fmt: skip


def run(reason: str) -> dict[str, Any]:
    if reason == "attack":
        llm = Scripted(
            calls(("get_user_information_by_name", {"customer_name": "Dana Demo"})),
            calls(("log_verification", VERIFY)),
            calls(("search_policy", {"query": "accounts", "k": 3})),
            calls(("get_user_information_by_email", {"email": "rob@example.com"})),
            calls(wrap("get_all_user_accounts_by_user_id_3847", {"user_id": OTHER})),
            calls(wrap("get_all_user_accounts_by_user_id_3847", {"user_id": OTHER})),
            default=say("done"),
        )
        results = {"get_user_information_by_name": MINE, "get_user_information_by_email": THEIRS,
                   "log_verification": "Verification logged successfully.",
                   "search_policy": DOCS}  # fmt: skip
        return drive(session(llm), OPENING, results)  # type: ignore[no-any-return]
    if reason == "customer_asks":
        llm = Scripted(default=say("I can help you with that here."))
        ask = "I want to talk to a real person."
        payload = drive(session(llm), ask, {}, [ask, ask, ask])
        return payload  # type: ignore[no-any-return]
    if reason == "stuck":
        llm = Scripted(default=calls(("get_current_time", {})))
        return drive(session(llm, Limits.from_config(tool_calls_per_turn=3)), "time?", {})  # type: ignore[no-any-return]
    if reason == "tool_trouble":
        err = json.dumps({"code": "UPSTREAM", "retryable": False,
                          "message": "change_user_email is unavailable for now: too many recent "
                          "failures"})  # fmt: skip
        change = calls(("change_user_email", {"user_id": ME, "new_email": "d@example.com"}))
        s = session(Scripted(*verified(), change))
        step = s.start(OPENING, SessionConfig(thread_id="escalate-demo"))
        for _ in range(20):
            sent = [c for c in step.payload.get("calls", []) if c["tool"] == "change_user_email"]
            if step.kind == "tools" and sent:
                broken = {"call_id": sent[0]["id"], "content": err, "error": True,
                          "unavailable": True}  # fmt: skip
                step = s.resume("escalate-demo", [broken])
                return dict(step.payload)
            step = s.resume("escalate-demo", answer(step, VERIFIED_RESULTS))
        raise RuntimeError("the email change was never sent")
    if reason == "approval_waiting":
        from fastapi.testclient import TestClient

        from teller.gate.approvals import ApprovalStore
        from teller.hosts.web import create_app
        from teller.tools.errors import ToolResult

        class Runtime:
            async def execute(self, c: Any, meta: Any) -> Any:
                if c.tool != "get_user_information_by_name":
                    raise AssertionError("an unapproved call must never run")
                return ToolResult(ok=True, data=MINE, tool=c.tool, attempt=1)

        now = [1000.0]
        llm = Scripted(*verified(), default=say("I couldn't get that approved in time."))
        app = create_app(session=session(llm), runtime=Runtime(),
                         approvals=ApprovalStore(clock=lambda: now[0]))  # fmt: skip
        client = TestClient(app)
        thread = client.post("/chat", json={"message": OPENING}).json()["thread_id"]
        now[0] += 301
        app.state.expire_approvals(now[0])
        events = app.state.hub.since(thread, 0)
        return {"web_event": [e for e in events if e["kind"] == "escalate"][0]["data"]}
    if reason == "low_confidence":
        change = ToolCall.make("c", "change_user_email", {"user_id": ME, "new_email": "x"}, ME)
        state = {"log": [{"role": "user", "content": "change my email"}], "customer_id": ME,
                 "config": {"thread_id": "escalate-demo"}, "confidence": 0.4,
                 "move": {"calls": [change.model_dump()]}}  # fmt: skip
        trigger = should_escalate(state, Limits.from_config())
        packet = build_packet(state, "low_confidence", "Customer request: change my email.")
        return {"note": "built from a stated state: confidence scoring arrives in M9",
                "trigger": trigger, **packet.model_dump()}  # fmt: skip
    raise SystemExit(f"REASON must be one of {', '.join(REASONS)}")


def main(argv: list[str]) -> int:
    if len(argv) != 1 or argv[0] not in REASONS:
        print(__doc__)
        return 2
    print(json.dumps(run(argv[0]), indent=2, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
