"""The context budget (HANDOFF "Context budget"; M1 review I7; decision 114): no model call goes
over 16,000 input tokens, earlier turns' tool results shrink to document IDs and titles at the
start of a turn, the prompt grows append-only within a turn, and the top k asked for is honoured."""

from __future__ import annotations

import json
from dataclasses import replace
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


KEPT = replace(BUDGET, evidence="kept")


def _search_log(turns: int, size: int = 3000) -> list[dict[str, Any]]:
    """`turns` customer turns, each with one search (k=3) and an answer, then a new question."""
    log: list[dict[str, Any]] = []
    for t in range(turns):
        log.append({"role": "user", "content": f"question {t}"})
        log.append(
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": f"s{t}",
                        "type": "function",
                        "function": {
                            "name": "search_policy",
                            "arguments": json.dumps({"query": f"q{t}", "k": 3}),
                        },
                    }
                ],
            }
        )
        result = kb_search_text(size=size, tag=f"t{t}")
        log.append({"role": "tool", "tool_call_id": f"s{t}", "content": result})
        log.append({"role": "assistant", "content": f"answer {t}"})
    log.append({"role": "user", "content": "next question"})
    return log


def test_kept_evidence_keeps_earlier_policy_text_shortened() -> None:
    log = _search_log(1)
    msgs = build_messages("SYSTEM", log, tool_schemas(), KEPT, NOTICES)
    old = [m for m in msgs if m["role"] == "tool"][0]["content"]
    assert "doc_t0_1" in old and "word" in old, "earlier policy text is kept, shortened"
    assert "doc_t0_4" not in old, "only the k documents asked for"
    assert len(old) < 3 * (KEPT.trimmed_doc_chars + 200)
    assert "Timing" not in old


def test_kept_evidence_drops_earlier_turns_before_cutting_this_turns_text() -> None:
    log = _search_log(6)[:-1]  # end inside turn 5: its search result is this turn's
    msgs = build_messages("SYSTEM", log, tool_schemas(), KEPT, NOTICES)
    assert total(msgs, tool_schemas()) <= KEPT.total_input
    this_turn = msgs[-2]["content"]
    assert "doc_t5_1" in this_turn and "word" in this_turn, "this turn's policy text survives"


def test_titles_mode_is_unchanged_by_default() -> None:
    assert BUDGET.evidence == "titles"


def test_kept_evidence_stays_within_budget_in_a_long_conversation() -> None:
    llm = ScriptedLLM(default=searching(6))
    d = deps(llm)
    d.budget = KEPT
    s = Session(d)
    big = kb_search_text()
    drive(s, s.start("What are the overdraft rules?", SessionConfig(thread_id="k")), "k", big)
    for turn in range(4):
        drive(s, s.resume("k", f"And what about case {turn}?"), "k", big)
    for seen in llm.seen:
        assert total(seen["messages"], seen["tools"] or []) <= KEPT.total_input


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


# ---------------------------------------------------------------------------------------------
# The multi-agent pattern's prompts (plan 06 task 4; decision 152)
# ---------------------------------------------------------------------------------------------

import pytest  # noqa: E402

from teller.core.context import (  # noqa: E402
    SECTIONS,
    BudgetExceeded,
    ContextBudget,
    PromptInput,
    build_prompt,
    select_tools,
)
from teller.core.types import PlanStep  # noqa: E402
from teller.tools.catalogue import load_catalogue  # noqa: E402

from .scripted import RoleLLM, multi_deps, planned  # noqa: E402

CB = ContextBudget.from_config()
T = load_prompts("v003")["notices"]["multi"]


def big_input(**kw: Any) -> PromptInput:
    base: dict[str, Any] = dict(
        instructions="Be helpful.",
        templates=T,
        task="do the step",
        state={
            "plan": {
                "revision": 3,
                "goal": "change the email",
                "steps": [
                    {
                        "id": f"s{i}",
                        "intent": "word " * 40,
                        "tools": [],
                        "justified_by": [],
                        "status": "done",
                    }
                    for i in range(40)
                ]
                + [
                    {
                        "id": "s99",
                        "intent": "log the verification",
                        "tools": [],
                        "justified_by": [],
                        "status": "active",
                    }
                ],
            },
            "verified_customer": "dv20yk6m2c",
        },  # fmt: skip
        facts=[
            {
                "id": f"f{i}",
                "text": f"fact {i} " + "x" * 300,
                "doc_id": f"doc_{i}",
                "origin": "record",
            }
            for i in range(200)
        ],
        turns=[
            {"role": "user" if i % 2 == 0 else "assistant", "content": f"turn {i} " + "y " * 800}
            for i in range(30)
        ],
        lessons=[f"lesson {i} " + "z" * 400 for i in range(40)],
        tools=[t for t in tool_schemas()],
    )
    base.update(kw)
    return PromptInput(**base)


def test_each_section_within_share() -> None:
    p = build_prompt("planner", big_input(), CB)
    for section in SECTIONS:
        assert p.sections[section] <= CB.share(section), section
    assert total(list(p), p.tools) <= CB.total_input


def test_fixed_section_over_share_raises() -> None:
    with pytest.raises(BudgetExceeded) as e:
        build_prompt("planner", big_input(instructions="rule " * 4000), CB)
    assert e.value.section == "instructions_and_policy"


def test_plan_collapses_finished_steps_then_refuses_to_cut() -> None:
    p = build_prompt("planner", big_input(), CB)
    body = p[1]["content"]
    assert "40 finished steps" in body and "log the verification" in body
    huge = big_input()
    huge.state["plan"]["steps"][-1]["intent"] = "w " * 6000
    with pytest.raises(BudgetExceeded) as e:
        build_prompt("planner", huge, CB)
    assert e.value.section == "plan_and_state"


def test_old_turns_summarized_state_intact() -> None:
    inp = big_input()
    p = build_prompt("planner", inp, CB)
    body = p[1]["content"]
    assert T["turns_summary"] in body, "older turns were shortened"
    assert "turn 29 " + "y " * 50 in body, "the newest turn is shown in full"
    assert "turn 0 " not in body or "…" in body
    assert '"verified_customer": "dv20yk6m2c"' in body, "verification status is intact"
    assert '"revision": 3' in body and "s99" in body, "the plan is intact"


def test_facts_keep_best_ranked() -> None:
    p = build_prompt("executor", big_input(), CB)
    body = p[1]["content"]
    assert "[f0] (record, doc doc_0) fact 0" in body and "[f1] " in body
    assert "[f199] " not in body
    assert "lower-ranked facts left out" in body


def test_only_relevant_tools_shown() -> None:
    hidden = "get_bank_account_transactions_9173"
    step = PlanStep(
        id="s1", intent="x", tools=["get_current_time", "search_policy", hidden, "no_such_tool"]
    )
    names = [s.name for s in select_tools(step, load_catalogue())]
    assert names == ["get_current_time", "KB_search", hidden]
    llm = RoleLLM(
        planner=[planned(("time and fees", ["get_current_time", "search_policy"]))],
        executor=[say("nothing")],
        defaults={"planner": say('{"steps": [], "respond": true, "reply": "ok"}')},
    )
    Session(multi_deps(llm), pattern="multi").start("hi", SessionConfig(thread_id="x"))
    shown = [t["function"]["name"] for t in llm.seen[1]["tools"]]
    assert shown == ["get_current_time", "search_policy"]
    assert estimate_tokens(llm.seen[1]["tools"]) <= CB.tool_schemas


def test_no_call_over_16000() -> None:
    n = [0]

    def searching(messages: list[dict[str, Any]]) -> Any:
        n[0] += 1
        return call(("search_policy", {"query": f"rule {n[0]}", "k": 5}))

    def reading(messages: list[dict[str, Any]]) -> Any:
        return say(json.dumps({"facts": [
            {"source": f"S{i}", "text": "a fact " + "f" * 390} for i in range(1, 6)
        ]}))  # fmt: skip

    def planning(messages: list[dict[str, Any]]) -> Any:
        return planned((f"search {n[0]}", ["search_policy"]))

    llm = RoleLLM(
        defaults={
            "planner": planning,
            "executor": searching,
            "reader": reading,
            "verifier": say('{"outcome": "accept", "score": 1, "reasons": []}'),
        }
    )
    d = multi_deps(llm)
    d.multi = None
    s = Session(d, pattern="multi")
    big = kb_search_text(n=10, size=6000)
    step = s.start("What are the overdraft rules? " + "please " * 300, SessionConfig(thread_id="c"))
    for _ in range(12):
        step = s.resume("c", [{"call_id": c["id"], "content": big, "error": False}
                              for c in step.payload["calls"]])  # fmt: skip
        assert step.kind == "tools"
    roles = {x["role"] for x in llm.seen}
    assert roles == {"planner", "executor", "reader", "verifier"}
    for seen in llm.seen:
        assert total(seen["messages"], seen["tools"] or []) <= CB.total_input, seen["role"]


def test_multi_agent_instructions_and_policy_fit_their_section() -> None:
    from tau2.domains.banking_knowledge.environment import get_environment

    policy = get_environment(retrieval_variant="bm25").get_policy()
    prompts = load_prompts("v003")
    assert estimate_tokens(prompts["planner"].replace("{policy}", policy)) <= CB.share(
        "instructions_and_policy"
    )
    for role in ("reader", "executor", "verifier"):
        assert estimate_tokens(prompts[role]) <= CB.share("instructions_and_policy"), role


def test_all_tools_arm_shows_every_visible_tool_within_the_total() -> None:
    from teller.core.agents.common import MultiConfig

    llm = RoleLLM(
        planner=[planned(("time", ["get_current_time"]))],
        executor=[say("nothing")],
        defaults={"planner": say('{"steps": [], "respond": true, "reply": "ok"}')},
    )
    d = multi_deps(llm)
    d.multi = MultiConfig.from_config(tool_selection="all")
    Session(d, pattern="multi").start("hi", SessionConfig(thread_id="x"))
    seen = llm.seen[1]
    assert len(seen["tools"]) == len(tool_schemas()), "every visible tool"
    assert seen["tools"][0]["function"]["name"] == "get_current_time", "the step's tools first"
    assert total(seen["messages"], seen["tools"]) <= CB.total_input


# --- decision 215: the live single agent's 150,000-token window ("full" evidence) --------------


FULL = replace(BUDGET, evidence="full", total_input=150_000)


def test_full_evidence_keeps_earlier_turns_whole() -> None:
    log = _search_log(6)
    record = "Record ID: u1\n" + "field: value\n" * 200  # longer than old_result_chars
    log[4:4] = [
        {"role": "user", "content": "my date of birth is 05/02/1969"},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "u",
                    "type": "function",
                    "function": {"name": "get_user_information_by_id", "arguments": "{}"},
                }
            ],
        },
        {"role": "tool", "tool_call_id": "u", "content": record},
        {"role": "assistant", "content": "verified"},
    ]
    msgs = build_messages("SYSTEM", log, tool_schemas(), FULL, NOTICES)
    assert msgs[0]["content"] == "SYSTEM", "nothing was left out"
    assert [m["content"] for m in msgs if m["role"] == "user"] == [
        m["content"] for m in log if m["role"] == "user"
    ]
    tools = [m["content"] for m in msgs if m["role"] == "tool"]
    assert record in tools, "an earlier record is not cut"
    first = next(t for t in tools if "doc_t0_1" in t)
    assert first.count("word") > 1000, "an earlier policy text is whole"


def test_full_evidence_prompt_only_grows_across_turns() -> None:
    # The provider's prompt cache needs an unchanged prefix, from one turn to the next as well.
    log = _search_log(3)
    before = build_messages("SYSTEM", log[:-1], tool_schemas(), FULL, NOTICES)
    after = build_messages("SYSTEM", log, tool_schemas(), FULL, NOTICES)
    assert after[: len(before)] == before


def test_full_evidence_still_obeys_its_budget() -> None:
    small = replace(FULL, total_input=12_000)
    log = _search_log(12)
    msgs = build_messages("SYSTEM", log, tool_schemas(), small, NOTICES)
    assert total(msgs, tool_schemas()) <= small.total_input
    assert msgs[-1]["content"] == "next question"
