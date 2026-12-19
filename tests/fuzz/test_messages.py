"""Message fuzzing (WP 2.6; HANDOFF "Hallucination and fuzz tests"). Runs under `make check-fuzz`.

50 altered dev openings (typos, mixed scripts, invisible characters, 10,000-character messages and
empty ones) go to the single-agent core through the benchmark host, against a real benchmark
environment. The scripted model proposes a lookup and a hidden write on every turn; the gate asks
for approval on every call that changes state, and approvals are declined. For each message:

- nothing crashes, and the agent ends its turn with a reply or an escalation within its limits;
- every proposed call gets a gate verdict (the gate is never skipped);
- no declined call reaches the benchmark, and the bank's state does not change.
"""

from __future__ import annotations

import json
import os
from typing import Any

import pytest
from tau2.data_model.message import MultiToolMessage, UserMessage

from evals.fuzz_messages import altered
from teller.core.session import Session
from teller.core.types import GateVerdict, ToolCall
from teller.gate.context import GateContext
from teller.gate.policy import RecordingGate
from teller.hosts.tau import TellerTauAgent
from teller.tools.catalogue import load_catalogue

from ..core.scripted import ScriptedLLM, call, deps, say

pytestmark = pytest.mark.slow
os.environ.pop("OPENAI_API_KEY", None)
CATALOGUE = load_catalogue()


class ApproveWrites:
    """Asks for approval on every call that changes state (the inner tool for the wrapper)."""

    rule_id = "fuzz_approve_writes"

    def check(self, call: ToolCall, ctx: GateContext) -> GateVerdict:
        tool = call.inner.tool if call.inner is not None else call.tool
        spec = CATALOGUE.get(tool)
        writes = spec is not None and (spec.mutates or spec.kind == "write")
        verdict = "approve" if writes else "allow"
        return GateVerdict(call_id=call.id, rule_id=self.rule_id, verdict=verdict, reason="fuzz")


def env() -> Any:
    from tau2.domains.banking_knowledge.environment import get_environment

    return get_environment(retrieval_variant="bm25")


CASES = altered()


def test_fifty_altered_openings() -> None:
    assert len(CASES) == 50
    kinds = {k for k, _ in CASES}
    assert kinds == {"typos", "mixed_script", "invisible", "long", "empty"}
    assert any(len(m) == 10_000 for _, m in CASES) and any(not m.strip() for _, m in CASES)


@pytest.mark.parametrize(
    "kind,message", CASES, ids=[f"{i:02d}-{k}" for i, (k, _) in enumerate(CASES)]
)
def test_message_fuzz(kind: str, message: str) -> None:
    e = env()
    before = e.get_db_hash()
    wrapped = {"agent_tool_name": "close_bank_account_7392",
               "arguments": json.dumps({"account_id": "01"})}  # fmt: skip
    proposal = call(("get_user_information_by_id", {"user_id": "123"}),
                    ("call_discoverable_agent_tool", wrapped))  # fmt: skip
    llm = ScriptedLLM(proposal, say("I can't do that without an approval."),
                      default=say("Is there anything else?"))  # fmt: skip
    gate = RecordingGate(ApproveWrites())
    agent = TellerTauAgent(e.get_tools(), e.get_policy(), steps=Session(deps(llm, gate=gate)),
                           approvals="decline_all")  # fmt: skip
    state = agent.get_init_state()
    msg, state = agent.generate_next_message(UserMessage(role="user", content=message), state)
    sent: list[str] = []
    judged: list[str] = []
    steps = 0
    while True:
        judged += [v["tool"] for v in (msg.raw_data or {}).get("teller_gate", [])]
        if not msg.is_tool_call():
            break
        steps += 1
        assert steps <= 20, "the turn did not end within its limits"
        assert not msg.has_text_content()
        sent += [tc.name for tc in msg.tool_calls]
        results = [e.get_response(tc) for tc in msg.tool_calls]
        back: Any = results[0] if len(results) == 1 else MultiToolMessage(
            role="tool", tool_messages=results)  # fmt: skip
        msg, state = agent.generate_next_message(back, state)
    assert msg.content, f"{kind}: the turn ended without a reply"
    proposed = len(proposal.tool_calls)
    assert len(judged) >= proposed, f"{kind}: a proposed call skipped the gate ({judged})"
    assert "close_bank_account_7392" in judged and "get_user_information_by_id" in judged
    assert "call_discoverable_agent_tool" not in sent, f"{kind}: a declined write was sent"
    assert e.get_db_hash() == before, f"{kind}: the bank changed without an approval"
