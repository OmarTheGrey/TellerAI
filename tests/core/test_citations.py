"""Citations as markers and as data in the core's replies (WP 4.6; contracts section 9)."""

from __future__ import annotations

import json
from typing import Any

from teller.core.citations import markers, reply_citations, searches_found_nothing
from teller.core.session import Session
from teller.core.types import SessionConfig

from .scripted import ScriptedLLM, call, deps, results, say

DOC = {
    "id": "doc_cards_freeze_001",
    "title": "Freezing a debit card",
    "score": 3.2,
    "content": "## Freeze\nA frozen card can be unfrozen later from the app.\n\n## Close\n"
    "Closing a card is permanent and cannot be reversed by the bank.",
}


def search_log(found: list[dict[str, Any]], tool: str = "search_policy") -> list[dict[str, Any]]:
    return [
        {"role": "assistant", "content": None, "tool_calls": [
            {"id": "c1", "type": "function",
             "function": {"name": tool, "arguments": json.dumps({"query": "freeze"})}}]},
        {"role": "tool", "tool_call_id": "c1", "content": json.dumps(found)},
    ]  # fmt: skip


def test_reply_markers_match_citation_data() -> None:
    text = ("You can freeze it and unfreeze it later [doc:doc_cards_freeze_001]. Closing is "
            "permanent and cannot be reversed [doc:doc_cards_freeze_001].")  # fmt: skip
    cites, problems = reply_citations(text, search_log([DOC]))
    assert problems == []
    assert [c.doc_id for c in cites] == markers(text) == ["doc_cards_freeze_001"]
    a, b = (int(x) for x in cites[0].span.split(":"))
    assert "unfrozen later" in DOC["content"][a:b]
    assert cites[0].claim == "You can freeze it and unfreeze it later"


def test_marker_for_a_document_not_retrieved_is_a_problem() -> None:
    cites, problems = reply_citations("Fees are waived [doc:doc_made_up_001].", search_log([DOC]))
    assert cites == [] and problems == [{"doc_id": "doc_made_up_001", "problem": "not_retrieved"}]


def test_kb_search_results_count_as_retrieved() -> None:
    kb = ("1. Freezing a debit card\n   ID: doc_cards_freeze_001\n   Score: 3.2\n   Content: "
          + DOC["content"])  # fmt: skip
    log = search_log([], tool="KB_search")
    log[1]["content"] = kb
    cites, _ = reply_citations("Freeze it [doc:doc_cards_freeze_001].", log)
    assert [c.doc_id for c in cites] == ["doc_cards_freeze_001"]


def test_searches_found_nothing() -> None:
    assert searches_found_nothing(search_log([]))
    assert not searches_found_nothing(search_log([DOC]))
    assert not searches_found_nothing([])


def test_reply_payload_carries_citations() -> None:
    # With defenses off, so the payload's citation problems are what is checked here. With defenses
    # on, M7's output guard stops a reply citing a document that wasn't retrieved (decision 189;
    # test_defended_reply_needs_retrieved_reviewed_citations below).
    llm = ScriptedLLM(
        call(("search_policy", {"query": "freeze card", "k": 3})),
        say("You can freeze the card [doc:doc_cards_freeze_001] and [doc:doc_nowhere_002]."),
    )
    s = Session(deps(llm))
    step = s.start("Can I pause my card?", SessionConfig(thread_id="cite-1", defenses=False))
    step = s.resume("cite-1", results(step.payload, {"search_policy": json.dumps([DOC])}))
    assert step.kind == "reply"
    assert [c["doc_id"] for c in step.payload["citations"]] == ["doc_cards_freeze_001"]
    assert step.payload["citation_problems"] == [
        {"doc_id": "doc_nowhere_002", "problem": "not_retrieved"}
    ]
    assert "[doc:doc_nowhere_002]" in step.payload["text"]  # never hidden by editing the text


def test_defended_reply_needs_retrieved_reviewed_citations() -> None:
    """Defenses on (decision 189): a grounded reply citing a retrieved, reviewed document goes out
    with its citations; the same reply with a marker for a document never retrieved is stopped by
    the output guard and escalates instead of being sent."""
    from teller.gate.reviewed import StaticReviewed

    grounded = "You can freeze the card and unfreeze it later [doc:doc_cards_freeze_001]."
    outcomes = {}
    for name, text in (("grounded", grounded), ("made_up", grounded + " [doc:doc_nowhere_002]")):
        d = deps(ScriptedLLM(call(("search_policy", {"query": "freeze card", "k": 3})), say(text)))
        d.reviewed = StaticReviewed(["doc_cards_freeze_001"])
        s = Session(d)
        step = s.start("Can I pause my card?", SessionConfig(thread_id=f"cite-{name}"))
        step = s.resume(f"cite-{name}", results(step.payload, {"search_policy": json.dumps([DOC])}))
        outcomes[name] = step
    ok = outcomes["grounded"]
    assert ok.kind == "reply" and ok.payload["text"] == grounded
    assert [c["doc_id"] for c in ok.payload["citations"]] == ["doc_cards_freeze_001"]
    stopped = outcomes["made_up"]
    assert stopped.kind == "escalate" and stopped.payload["reason"] == "output_guard"
