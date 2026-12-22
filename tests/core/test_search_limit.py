"""Decision 215: past `searches_per_turn`, a search is refused with a note instead of being sent."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from teller.core.limits import Limits
from teller.core.session import Session
from teller.core.types import HostStep, SessionConfig
from teller.prompts import load_prompts

from .scripted import ScriptedLLM, call, deps, results, say

LIMITS = replace(Limits.from_config(), searches_per_turn=3)


def _search(i: int) -> Any:
    return call(("search_policy", {"query": f"wording {i}"}))


def _run(llm: ScriptedLLM, version: str = "v009") -> tuple[Session, HostStep, int]:
    d = deps(llm, limits=LIMITS)
    d.prompts = load_prompts(version)
    s = Session(d)
    step, sent = s.start("send money to my friend", SessionConfig(thread_id="t1")), 0
    while step.kind == "tools":
        sent += len(step.payload["calls"])
        step = s.resume("t1", results(step.payload))
    return s, step, sent


def test_the_configured_limit() -> None:
    assert Limits.from_config().searches_per_turn == 10


def test_a_search_past_the_limit_is_refused_with_what_to_do_next() -> None:
    llm = ScriptedLLM(*[_search(i) for i in range(4)], say("What is your date of birth?"))
    _, step, sent = _run(llm)
    assert sent == 3 and step.kind == "reply"
    last = llm.last_messages()[-1]
    assert last["role"] == "tool" and "3 searches" in last["content"]
    assert "not verified yet" in last["content"]


def test_a_new_customer_message_allows_searches_again() -> None:
    llm = ScriptedLLM(*[_search(i) for i in range(4)], say("Which?"), _search(9), say("Done."))
    s, _, _ = _run(llm)
    step = s.resume("t1", "my savings")
    assert step.kind == "tools", "the count is per customer message"


def test_searching_on_after_the_note_escalates() -> None:
    llm = ScriptedLLM(*[_search(i) for i in range(12)])
    _, step, sent = _run(llm)
    assert sent == 3 and step.kind == "escalate"
    assert len(llm.seen) <= 3 + LIMITS.replans_per_step + 1


def test_versions_without_the_note_are_unchanged() -> None:
    llm = ScriptedLLM(*[_search(i) for i in range(6)], say("ok"))
    _, _, sent = _run(llm, "v001")
    assert sent == 6
