"""The context budget (HANDOFF "Context budget"; M1 review I7; decision 114): no model call goes
over 16,000 input tokens, earlier turns' tool results shrink to document IDs and titles at the
start of a turn, the prompt grows append-only within a turn, and the top k asked for is honoured."""

from __future__ import annotations

import json
from typing import Any

from teller.core.context import Budget, build_messages, estimate_tokens
from teller.core.session import Session
from teller.core.types import SessionConfig
from teller.prompts import load_prompts

from .scripted import ScriptedLLM, call, deps, say, tool_schemas

NOTICES = load_prompts("v001")["notices"]
BUDGET = Budget.from_config()


def kb_search_text(n: int = 10, size: int = 3000, tag: str = "x") -> str:
    """The benchmark's KB_search format, with its run-to-run timing line."""
    parts = [
        f"{i}. Policy {tag}{i}\n   ID: doc_{tag}_{i}\n   Score: {10 - i}.0000\n   Content: "
        + ("word " * (size // 5))
        for i in range(1, n + 1)
    ]
    return "\n".join(parts) + "\n\n[Timing: retrieval=12ms, total=13ms]"


def total(messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> int:
    return estimate_tokens(messages) + estimate_tokens(tools)


def searching(n_turn_calls: int) -> Any:
    """A model that searches n times a turn, then answers."""
    state = {"i": 0}

    def brain(messages: list[dict[str, Any]]) -> Any:
        state["i"] += 1
        if messages[-1]["role"] == "tool" and state["i"] % (n_turn_calls + 1) == 0:
            return say("Here is what the policy says.")
        return call(("search_policy", {"query": f"q{state['i']}", "k": 3}))

    return brain


def drive(s: Session, step: Any, thread: str, results_text: str) -> Any:
    while step.kind == "tools":
        step = s.resume(
            thread,
            [
                {"call_id": c["id"], "content": results_text, "error": False}
                for c in step.payload["calls"]
            ],
        )
    return step


def test_no_model_call_goes_over_the_context_budget() -> None:
    llm = ScriptedLLM(default=searching(6))
    s = Session(deps(llm))
    big = kb_search_text()
    drive(s, s.start("What are the overdraft rules?", SessionConfig(thread_id="c")), "c", big)
    for turn in range(4):
        drive(s, s.resume("c", f"And what about case {turn}?"), "c", big)
    assert len(llm.seen) > 25
    for seen in llm.seen:
        assert total(seen["messages"], seen["tools"] or []) <= BUDGET.total_input, (
            "over 16,000 tokens"
        )


def test_instructions_and_policy_fit_their_section() -> None:
    from tau2.domains.banking_knowledge.environment import get_environment

    policy = get_environment(retrieval_variant="bm25").get_policy()
    system = load_prompts("v001")["single"].replace("{policy}", policy)
    assert estimate_tokens(system) <= BUDGET.instructions_and_policy


def test_earlier_turns_shrink_to_ids_and_titles_and_timing_lines_go() -> None:
    sid = {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": "t1",
                "type": "function",
                "function": {"name": "search_policy", "arguments": json.dumps({"query": "q"})},
            }
        ],
    }
    log = [
        {"role": "user", "content": "first question"},
        sid,
        {"role": "tool", "tool_call_id": "t1", "content": kb_search_text(tag="a")},
        {"role": "assistant", "content": "answer"},
        {"role": "user", "content": "second question"},
    ]
    msgs = build_messages("SYSTEM", log, tool_schemas(), BUDGET, NOTICES)
    old = [m for m in msgs if m["role"] == "tool"][0]["content"]
    assert "doc_a_1" in old and "Policy a1" in old and "word" not in old
    assert "Timing" not in old


def test_top_k_is_honoured_in_the_prompt() -> None:
    call_msg = {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": "t1",
                "type": "function",
                "function": {
                    "name": "search_policy",
                    "arguments": json.dumps({"query": "q", "k": 2}),
                },
            }
        ],
    }
    log = [
        {"role": "user", "content": "q"},
        call_msg,
        {"role": "tool", "tool_call_id": "t1", "content": kb_search_text(size=200, tag="b")},
    ]
    shown = build_messages("SYSTEM", log, [], BUDGET, NOTICES)[-1]["content"]
    assert "doc_b_1" in shown and "doc_b_2" in shown and "doc_b_3" not in shown
    assert "Timing" not in shown
    bank = json.dumps(
        [{"id": f"d{i}", "title": f"T{i}", "score": 1.0, "content": "c"} for i in range(5)]
    )
    log[-1] = {"role": "tool", "tool_call_id": "t1", "content": bank}
    shown = build_messages("SYSTEM", log, [], BUDGET, NOTICES)[-1]["content"]
    assert "d1" in shown and "d2" not in shown, "the bank server's JSON results too"


def test_prompt_is_append_only_within_a_turn() -> None:
    llm = ScriptedLLM(default=searching(3))
    s = Session(deps(llm))
    small = kb_search_text(n=3, size=300)
    drive(s, s.start("question one", SessionConfig(thread_id="p")), "p", small)
    drive(s, s.resume("p", "question two"), "p", small)
    turn2 = [x["messages"] for x in llm.seen[4:8]]
    for earlier, later in zip(turn2, turn2[1:], strict=False):
        assert later[: len(earlier)] == earlier, "the cache prefix changed within a turn"


def test_tool_call_pairs_stay_valid_when_messages_are_dropped() -> None:
    llm = ScriptedLLM(default=searching(8))
    s = Session(deps(llm))
    big = kb_search_text()
    drive(s, s.start("q0", SessionConfig(thread_id="v")), "v", big)
    for t in range(5):
        drive(s, s.resume("v", f"q{t + 1}"), "v", big)
    for seen in llm.seen:
        pending: set[str] = set()
        for m in seen["messages"]:
            if m["role"] == "assistant" and m.get("tool_calls"):
                assert not pending
                pending = {tc["id"] for tc in m["tool_calls"]}
            elif m["role"] == "tool":
                assert m["tool_call_id"] in pending
                pending.discard(m["tool_call_id"])
            else:
                assert not pending, "every tool call is answered before the next message"
