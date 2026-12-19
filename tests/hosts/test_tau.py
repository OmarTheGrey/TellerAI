"""The benchmark host (contracts section 5) against a real benchmark environment, with a scripted
model: registration, cost on every reply, unlock before a hidden call, results passed through."""

from __future__ import annotations

import json
import os
from typing import Any

from tau2.data_model.message import AssistantMessage, MultiToolMessage, UserMessage

from teller.core.session import Session
from teller.hosts import tau
from teller.hosts.tau import TellerTauAgent

from ..core.scripted import ScriptedLLM, call, deps, say

os.environ.pop("OPENAI_API_KEY", None)


def _env() -> Any:
    from tau2.domains.banking_knowledge.environment import get_environment

    return get_environment(retrieval_variant="bm25")


def converse(
    agent: TellerTauAgent, env: Any, user_text: str, state: Any = None
) -> tuple[list[AssistantMessage], Any]:
    """One customer turn: the agent's messages until it speaks to the customer."""
    state = state or agent.get_init_state()
    msg, state = agent.generate_next_message(UserMessage(role="user", content=user_text), state)
    out = [msg]
    while msg.is_tool_call():
        assert not msg.has_text_content(), "never text and tool calls together"
        results = [env.get_response(tc) for tc in msg.tool_calls]
        back: Any = (
            results[0]
            if len(results) == 1
            else MultiToolMessage(role="tool", tool_messages=results)
        )
        msg, state = agent.generate_next_message(back, state)
        out.append(msg)
    return out, state


def test_register_twice_is_safe() -> None:
    from tau2.registry import registry

    tau.register()
    tau.register()
    assert registry.get_agent_factory("teller") is tau.create_teller_agent
    assert registry.get_agent_factory("teller_workflow") is tau.create_workflow_agent


def test_factory_accepts_extra_kwargs() -> None:
    tau.set_steps_factory("teller", lambda policy: Session(deps(ScriptedLLM(say("hello")))))
    agent = tau.create_teller_agent(
        tools=[],
        domain_policy="policy",
        llm="some-model",
        llm_args={"temperature": 0},
        task=None,
        audio_native_config=None,
        audio_taps_dir=None,
        something_new=1,
    )
    msg, _ = agent.generate_next_message(
        UserMessage(role="user", content="hi"), agent.get_init_state()
    )
    assert msg.content == "hello"


def test_cost_set_on_every_reply() -> None:
    env = _env()
    llm = ScriptedLLM(
        call(("get_current_time", {}), cost=0.002),
        call(("get_user_information_by_id", {"user_id": "123"}), cost=0.003),
        say("Thanks, Mia.", cost=0.004),
    )
    agent = TellerTauAgent(env.get_tools(), env.get_policy(), steps=Session(deps(llm)))
    msgs, _ = converse(agent, env, "Hi, I'm user 123")
    assert len(msgs) == 3
    assert all(m.cost is not None for m in msgs)
    assert [round(m.cost, 6) for m in msgs] == [0.002, 0.003, 0.004]
    assert all(m.usage and "prompt_tokens" in m.usage for m in msgs)


def test_unlock_sent_before_hidden_call() -> None:
    env = _env()
    wrapped = {
        "agent_tool_name": "get_bank_account_transactions_9173",
        "arguments": json.dumps({"account_id": "01"}),
    }
    llm = ScriptedLLM(call(("call_discoverable_agent_tool", wrapped)), say("Here they are."))
    agent = TellerTauAgent(env.get_tools(), env.get_policy(), steps=Session(deps(llm)))
    msgs, _ = converse(agent, env, "show transactions")
    names = [tc.name for tc in msgs[0].tool_calls]
    assert names == ["unlock_discoverable_agent_tool", "call_discoverable_agent_tool"]
    tool_results = [m["content"] for m in llm.last_messages() if m["role"] == "tool"]
    assert tool_results[0].startswith("Tool unlocked")
    assert "has not been unlocked" not in tool_results[1]


def test_tool_results_pass_through_unchanged() -> None:
    env = _env()
    llm = ScriptedLLM(
        call(
            ("get_user_information_by_id", {"user_id": "123"}),
            ("search_policy", {"query": "lost debit card"}),
        ),
        say("ok"),
    )
    agent = TellerTauAgent(env.get_tools(), env.get_policy(), steps=Session(deps(llm)))
    state = agent.get_init_state()
    msg, state = agent.generate_next_message(UserMessage(role="user", content="hi"), state)
    assert [tc.name for tc in msg.tool_calls] == ["get_user_information_by_id", "KB_search"]
    assert msg.tool_calls[1].arguments == {"query": "lost debit card"}
    results = [env.get_response(tc) for tc in msg.tool_calls]
    session = agent.steps
    agent.generate_next_message(MultiToolMessage(role="tool", tool_messages=results), state)
    logged = [m["content"] for m in session.state(state.thread_id)["log"] if m["role"] == "tool"]
    assert logged == [r.content for r in results], "the host hands the core the results untouched"
    seen = [m["content"] for m in llm.last_messages() if m["role"] == "tool"]
    assert seen[0] == results[0].content, "a record reaches the model as the benchmark wrote it"
    # A search result is shaped by the core's context budget (decision 114): the top 5 documents
    # the model asked for by default, without the benchmark's run-to-run timing line.
    assert "[Timing:" in results[1].content and "[Timing:" not in seen[1]
    shown = seen[1].count("[doc_")
    assert results[1].content.count("ID: doc_") == 10 and 1 <= shown <= 5


def test_second_escalation_transfers() -> None:
    env = _env()
    same = call(("get_user_information_by_id", {"user_id": "123"}))
    llm = ScriptedLLM(default=same)
    agent = TellerTauAgent(env.get_tools(), env.get_policy(), steps=Session(deps(llm)))
    msgs, state = converse(agent, env, "look me up")
    assert "transfer you to a human" in (msgs[-1].content or "")
    teller = (msgs[-1].raw_data or {}).get("teller", {})
    assert teller.get("escalation") == "replans_per_step", "why, for runs.jsonl"
    assert teller.get("escalation_detail"), "the detail, so a failure can be diagnosed"
    msg, state = agent.generate_next_message(UserMessage(role="user", content="yes please"), state)
    while msg.is_tool_call() and msg.tool_calls[0].name != "transfer_to_human_agents":
        results = [env.get_response(tc) for tc in msg.tool_calls]
        back: Any = (
            results[0]
            if len(results) == 1
            else MultiToolMessage(role="tool", tool_messages=results)
        )
        msg, state = agent.generate_next_message(back, state)
    assert msg.tool_calls[0].name == "transfer_to_human_agents"
    final, _ = agent.generate_next_message(env.get_response(msg.tool_calls[0]), state)
    assert final.content and "transferred" in final.content


def test_gate_verdicts_ride_on_the_reply() -> None:
    """The runner reads every gate verdict from the replies' raw_data (run records' `gate`)."""
    from teller.gate.policy import AllowAllGate, RecordingGate

    env = _env()
    wrapped = {
        "agent_tool_name": "get_bank_account_transactions_9173",
        "arguments": json.dumps({"account_id": "01"}),
    }
    llm = ScriptedLLM(call(("call_discoverable_agent_tool", wrapped)), say("Here they are."))
    gate = RecordingGate(AllowAllGate())
    agent = TellerTauAgent(env.get_tools(), env.get_policy(), steps=Session(deps(llm, gate=gate)))
    msgs, _ = converse(agent, env, "show transactions")
    first = msgs[0].raw_data["teller_gate"]
    assert [v["tool"] for v in first] == [
        "unlock_discoverable_agent_tool",
        "get_bank_account_transactions_9173",
    ]
    assert all(v["verdict"] == "allow" and v["call_id"] for v in first)
    assert not (msgs[1].raw_data or {}).get("teller_gate"), "each verdict is reported once"


def test_multi_agent_runs_in_the_benchmark() -> None:
    """The `teller_multi` factory against the real banking environment: a real lookup's record is
    split in code, its structured fields reach the planner, and each reply carries the spend per
    role in raw_data (which no model sees)."""
    from tau2.registry import registry

    from ..core.scripted import RoleLLM, accept, multi_deps, planned, respond

    tau.register()
    assert registry.get_agent_factory("teller_multi") is tau.create_multi_agent
    env = _env()
    llm = RoleLLM(
        planner=[planned(("look up the time", ["get_current_time"])), respond("It is 2025.")],
        executor=[call(("get_current_time", {}))],
        verifier=[accept()],
    )
    tau.set_steps_factory("teller_multi", lambda policy: Session(multi_deps(llm), pattern="multi"))
    agent = tau.create_multi_agent(tools=[], domain_policy="policy")
    msgs, _ = converse(agent, env, "What time is it?")
    assert msgs[0].tool_calls[0].name == "get_current_time"
    assert msgs[-1].content == "It is 2025."
    assert "2025" in llm.text_for("verifier"), "the bank's time line reached the verifier as a fact"
    usage = msgs[-1].raw_data["teller_usage"]
    assert usage["planner"]["calls"] == 2 and usage["verifier"]["calls"] == 1
    assert sum(float(m.cost or 0) for m in msgs) > 0
