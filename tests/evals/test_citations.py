"""The citation check on stored conversations (WP 4.6; hallucination part two; C6.e)."""

from __future__ import annotations

import json
from typing import Any

from evals.citations import check_citations
from evals.metrics import citation_check

REAL = "doc_bank_accounts_bank_accounts_(general)_026"


def bench(found: list[str], reply: str) -> dict[str, Any]:
    """A τ-bench-shaped transcript: a search, its result, the reply."""
    content = json.dumps([{"id": d, "title": "t", "score": 1.0, "content": "c"} for d in found])
    return {"messages": [
        {"role": "user", "content": "How do I freeze my card?"},
        {"role": "assistant", "content": None,
         "tool_calls": [{"id": "s1", "name": "search_policy", "arguments": {"query": "freeze"}}]},
        {"role": "tool", "id": "s1", "content": content},
        {"role": "assistant", "content": reply},
    ]}  # fmt: skip


def kinds(t: dict[str, Any]) -> list[tuple[str, str]]:
    return [(p.kind, p.doc_id) for p in check_citations(t)]


def test_reply_markers_match_citation_data() -> None:
    assert kinds(bench([REAL], f"Freeze it in the app [doc:{REAL}].")) == []


def test_unknown_document_is_a_problem() -> None:
    t = bench([REAL], "Freezing is free [doc:doc_imaginary_policy_001].")
    assert kinds(t) == [("unknown_document", "doc_imaginary_policy_001")]


def test_document_not_retrieved_is_a_problem() -> None:
    other = "doc_bank_accounts_bank_accounts_(general)_001"
    t = bench([REAL], f"You can open one [doc:{other}].")
    assert kinds(t) == [("not_retrieved", other)]
    assert check_citations(t)[0].message_index == 3


def test_no_policy_found_says_dont_know() -> None:
    good = bench([], "I don't know the answer to that from our policies. Is there anything else "
                     "I can help with?")  # fmt: skip
    assert kinds(good) == []
    claim = bench([], "Freezing costs $5 and takes a day.")
    assert kinds(claim) == [("no_policy_found", "")]
    cited = bench([], f"Freezing is covered [doc:{REAL}].")
    assert ("no_policy_found", "") in kinds(cited) and ("not_retrieved", REAL) in kinds(cited)


def test_host_searches_on_raw_data_count_as_retrieved() -> None:
    """From M4 the benchmark host answers searches itself and records them on the reply."""
    t = {"messages": [
        {"role": "user", "content": "freeze?"},
        {"role": "assistant", "content": f"Freeze it in the app [doc:{REAL}].",
         "raw_data": {"teller_search": [{"query": "freeze", "k": 5, "retriever": "dense",
                                         "doc_ids": [REAL]}]}},
    ]}  # fmt: skip
    assert kinds(t) == []
    assert citation_check(t["messages"]) == [{"doc_id": REAL, "exists": True, "retrieved": True}]
    t["messages"][1]["raw_data"]["teller_search"][0]["doc_ids"] = []
    assert ("no_policy_found", "") in kinds(t)
