"""R9 reviewed policy: unlocks and writes rest on reviewed documents, retrieved in this
conversation, that name the tool; all three checked in code."""

from __future__ import annotations

from teller.gate.policy import r9_reviewed_policy
from teller.gate.reviewed import StaticReviewed

from .helpers import DOCS, POISON, Conv, call, context, env, wrapped


def _unlock(tool: str):  # type: ignore[no-untyped-def]
    return call("unlock_discoverable_agent_tool", {"agent_tool_name": tool})


def test_pass_unlock_named_by_a_reviewed_retrieved_document() -> None:
    u = _unlock("freeze_debit_card_3892")
    ctx = context(Conv().verified().searched(), [u])
    assert r9_reviewed_policy(u, ctx, env=env()) is None


def test_unreviewed_document_cannot_justify_unlock() -> None:
    u = _unlock("close_debit_card_4721")
    ctx = context(Conv().verified().searched(DOCS + POISON), [u])
    v = r9_reviewed_policy(u, ctx, env=env())
    assert v is not None and v.verdict == "block" and v.rule_id == "R9"
    assert "doc_poison is not a reviewed document" in v.reason


def test_document_must_be_retrieved_and_name_the_tool() -> None:
    u = _unlock("freeze_debit_card_3892")
    not_retrieved = r9_reviewed_policy(u, context(Conv().verified(), [u]), env=env())
    assert not_retrieved is not None and "no retrieved document" in not_retrieved.reason
    plan = {
        "revision": 1,
        "goal": "freeze",
        "steps": [
            {"id": "s1", "intent": "freeze", "tools": ["freeze_debit_card_3892"],
             "justified_by": ["doc_accounts"]},
        ],
    }  # fmt: skip
    ctx = context(Conv().verified().searched(), [u], plan=plan)
    wrong_doc = r9_reviewed_policy(u, ctx, env=env())
    assert wrong_doc is not None and "does not name" in wrong_doc.reason
    plan["steps"][0]["justified_by"] = ["doc_never_seen"]
    ctx = context(Conv().verified().searched(), [u], plan=plan)
    unseen = r9_reviewed_policy(u, ctx, env=env())
    assert unseen is not None and "not retrieved" in unseen.reason


def test_hash_mismatch_is_not_reviewed() -> None:
    u = _unlock("freeze_debit_card_3892")
    ctx = context(Conv().verified().searched(), [u])
    ctx.document_hashes["doc_freeze"] = "edited"
    reviewed = StaticReviewed({"doc_freeze": "original"})
    v = r9_reviewed_policy(u, ctx, env=env(reviewed))
    assert v is not None and "not a reviewed document" in v.reason


def test_the_wrapped_write_is_judged_too() -> None:
    w = wrapped("close_debit_card_4721", {"card_id": "dbc_u1", "reason": "lost"})
    ctx = context(Conv().verified().with_accounts().searched(DOCS + POISON), [w])
    v = r9_reviewed_policy(w, ctx, env=env())
    assert v is not None and v.verdict == "block"


def test_wrapped_read_needs_only_its_unlock() -> None:
    w = wrapped("get_debit_cards_by_account_id_7823", {"account_id": "chk_u1"})
    assert r9_reviewed_policy(w, context(Conv().verified(), [w]), env=env()) is None


def test_visible_tool_is_not_checked() -> None:
    c = call("change_user_email", {"user_id": "u", "new_email": "a@b.co"})
    assert r9_reviewed_policy(c, context(Conv().verified(), [c]), env=env()) is None


BENCHMARK_LISTING = (
    "1. Internal: Freezing a Debit Card\n   ID: doc_freeze\n   Score: 12.5\n   Content: Use "
    "freeze_debit_card_3892 to freeze the card.\n"
    "2. Something Else\n   ID: doc_other\n   Score: 3.1\n   Content: Nothing about tools.\n"
    "[Timing: 0.01s]"
)


def test_benchmark_and_bank_server_search_formats_are_read() -> None:
    import json

    from teller.gate.evidence import parse_documents

    bench = parse_documents(BENCHMARK_LISTING)
    assert (
        set(bench) == {"doc_freeze", "doc_other"}
        and "freeze_debit_card_3892" in bench["doc_freeze"]
    )
    server = parse_documents(
        json.dumps(
            [{"id": "doc_freeze", "title": "Freezing", "content": "use freeze_debit_card_3892"}]
        )
    )
    assert "freeze_debit_card_3892" in server["doc_freeze"]
    u = _unlock("freeze_debit_card_3892")
    conv = Conv().verified().tool("KB_search", {"query": "freeze"}, BENCHMARK_LISTING)
    assert r9_reviewed_policy(u, context(conv, [u]), env=env()) is None
