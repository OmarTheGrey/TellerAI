"""From M4 the benchmark host answers search_policy itself with Teller's retriever, and sends
nothing to the benchmark (contracts section 5; WP 4.7). A pre-M4 profile still uses KB_search."""

from __future__ import annotations

import json
import os
from typing import Any

import pytest
from tau2.data_model.message import MultiToolMessage, UserMessage

from evals.citations import check_citations
from teller.core.context import Budget
from teller.core.session import Session
from teller.hosts import tau
from teller.hosts.tau import TellerTauAgent
from teller.knowledge.search import KB_SEARCH, retriever_from_profile

from ..core.scripted import ScriptedLLM, call, deps, say

os.environ.pop("OPENAI_API_KEY", None)
DOC = "doc_bank_accounts_bank_accounts_(general)_026"


def _env() -> Any:
    from tau2.domains.banking_knowledge.environment import get_environment

    return get_environment(retrieval_variant="bm25")


@pytest.fixture(autouse=True)
def _reset() -> Any:
    yield
    tau.set_retriever(KB_SEARCH)


def agent_for(llm: ScriptedLLM, retriever: str) -> TellerTauAgent:
    tau.set_retriever(retriever)
    tau.set_steps_factory(tau.AGENT_NAME, lambda policy: Session(deps(llm)))
    env = _env()
    return tau.create_teller_agent(env.get_tools(), env.get_policy())


def test_search_answered_by_host_not_benchmark() -> None:
    llm = ScriptedLLM(
        call(("search_policy", {"query": "freeze debit card temporarily", "k": 3})),
        say(f"You can freeze it and unfreeze it later [doc:{DOC}]."),
    )
    agent = agent_for(llm, "bm25")
    state = agent.get_init_state()
    msg, state = agent.generate_next_message(
        UserMessage(role="user", content="pause my card"), state
    )
    assert not msg.is_tool_call(), "the benchmark received a call it should never see"
    assert msg.content and DOC in msg.content
    # The model saw the host's answer: search_policy's JSON list, the 3 it asked for.
    tool_msgs = [m for m in llm.last_messages() if m["role"] == "tool"]
    assert len(tool_msgs) == 1 and DOC in tool_msgs[0]["content"]
    # The search rides on the reply for the citation checks; no model sees raw_data.
    searches = msg.raw_data["teller_search"]
    assert searches[0]["retriever"] == "bm25" and DOC in searches[0]["doc_ids"]
    assert len(searches[0]["doc_ids"]) == 3
    transcript = {"messages": [{"role": "user", "content": "pause my card"},
                               msg.model_dump(mode="json")]}  # fmt: skip
    assert check_citations(transcript) == []


def test_search_and_bank_call_in_one_step() -> None:
    llm = ScriptedLLM(
        call(
            ("get_user_information_by_id", {"user_id": "123"}),
            ("search_policy", {"query": "freeze debit card"}),
        ),  # fmt: skip
        say("done"),
    )
    agent = agent_for(llm, "bm25")
    env = _env()
    state = agent.get_init_state()
    msg, state = agent.generate_next_message(UserMessage(role="user", content="hi"), state)
    assert [tc.name for tc in msg.tool_calls] == ["get_user_information_by_id"]
    results = [env.get_response(tc) for tc in msg.tool_calls]
    back = MultiToolMessage(role="tool", tool_messages=results) if len(results) > 1 else results[0]
    msg, state = agent.generate_next_message(back, state)
    log = agent.steps.state(state.thread_id)["log"]  # type: ignore[attr-defined]
    tool_log = [m for m in log if m["role"] == "tool"]
    assert len(tool_log) == 2, "both results reached the core"
    found = json.loads(tool_log[1]["content"])
    assert found and {"id", "title", "score", "content"} == set(found[0])


def test_search_with_no_match_returns_empty_list() -> None:
    llm = ScriptedLLM(call(("search_policy", {"query": "zzqx vvkw"})),
                      say("I don't know; is there anything else I can help with?"))  # fmt: skip
    agent = agent_for(llm, "bm25")
    msg, _ = agent.generate_next_message(UserMessage(role="user", content="?"),
                                         agent.get_init_state())  # fmt: skip
    assert [m["content"] for m in llm.last_messages() if m["role"] == "tool"] == ["[]"]
    assert msg.raw_data["teller_search"][0]["doc_ids"] == []


def test_old_profile_still_uses_bm25() -> None:
    """A recording made before M4 (profile `bm25 (KB_search)`) replays: its searches still go to
    the benchmark's KB_search, which runs the benchmark's BM25."""
    assert retriever_from_profile("bm25 (KB_search)") == KB_SEARCH
    llm = ScriptedLLM(call(("search_policy", {"query": "lost debit card"})), say("ok"))
    agent = agent_for(llm, "bm25 (KB_search)")
    msg, _ = agent.generate_next_message(UserMessage(role="user", content="hi"),
                                         agent.get_init_state())  # fmt: skip
    assert [tc.name for tc in msg.tool_calls] == ["KB_search"]
    assert msg.tool_calls[0].arguments == {"query": "lost debit card"}
    assert "teller_search" not in (msg.raw_data or {})


def test_replay_of_ci12_keeps_its_recorded_retriever() -> None:
    from evals.record import set_path
    from teller.recorded.store import RecordingSet

    if not set_path("ci12").exists():
        pytest.skip("no ci12 recording")
    profile = RecordingSet(set_path("ci12")).profile
    assert retriever_from_profile(str(profile.get("retriever") or KB_SEARCH)) == KB_SEARCH


def _live_agent(llm: ScriptedLLM) -> TellerTauAgent:
    from dataclasses import replace

    d = deps(llm)
    d.budget = replace(Budget.from_config(evidence="full"), min_docs=100, tool_result_chars=40_000)
    tau.set_retriever(KB_SEARCH)
    tau.set_run_options(product_pages=True)
    tau.set_steps_factory(tau.AGENT_NAME, lambda policy: Session(d))
    env = _env()
    return tau.create_teller_agent(env.get_tools(), env.get_policy())


def test_live_kb_search_gives_whole_documents_and_the_products_pages() -> None:
    """Decision 218. The benchmark still answers the search. The agent gets each document whole
    (numbered steps used to end it), and the named product's pages."""
    llm = ScriptedLLM(
        call(("search_policy", {"query": "Gold Plus savings maintenance fee waiver"})), say("ok")
    )
    try:
        agent = _live_agent(llm)
        env = _env()
        state = agent.get_init_state()
        msg, state = agent.generate_next_message(UserMessage(role="user", content="fee?"), state)
        assert [tc.name for tc in msg.tool_calls] == ["KB_search"]
        reply, state = agent.generate_next_message(env.get_response(msg.tool_calls[0]), state)
        shown = next(m["content"] for m in llm.last_messages() if m["role"] == "tool")
        assert "minimum balance requirement is $25,000" in shown
        ids = reply.raw_data["teller_search"][0]["doc_ids"]
        assert "doc_savings_accounts_gold_plus_account_005" in ids
    finally:
        tau.set_run_options()


def test_live_closing_policy_keeps_its_numbered_steps() -> None:
    llm = ScriptedLLM(
        call(
            ("search_policy", {"query": "close bank account procedure transfer remaining balance"})
        ),
        say("ok"),
    )
    try:
        agent = _live_agent(llm)
        env = _env()
        state = agent.get_init_state()
        msg, state = agent.generate_next_message(UserMessage(role="user", content="close"), state)
        agent.generate_next_message(env.get_response(msg.tool_calls[0]), state)
        shown = next(m["content"] for m in llm.last_messages() if m["role"] == "tool")
        assert "Use close_bank_account_7392 to close the account." in shown
    finally:
        tau.set_run_options()
