"""A citation of a document whose ID holds parentheses is read whole (decision 215). The guard's
pattern stopped at the bracket, so a correct cited reply was blocked as citing an unretrieved
document and the conversation escalated."""

from __future__ import annotations

from pathlib import Path

import pytest

from teller.guards.output import _DOC_ID, OutputContext, check_output

DOCS = (
    Path(__file__).resolve().parents[2]
    / "evals/tau2-bench/data/tau2/domains/banking_knowledge/documents"
)

GREEN = "doc_checking_accounts_green_account_(checking)_001"
GENERAL = "doc_bank_accounts_bank_accounts_(general)_017"
FEE_FREE = "doc_checking_accounts_green_fee-free_account_005"


def ctx(*docs: str, reviewed: bool = True) -> OutputContext:
    return OutputContext(
        documents={d: "Incoming domestic wire fee: $15.00" for d in docs},
        reviewed=list(docs) if reviewed else [],
    )


@pytest.mark.parametrize("doc", [GREEN, GENERAL, FEE_FREE])
def test_cited_retrieved_document_is_allowed(doc: str) -> None:
    for reply in (f"The fee is $15.00 [doc:{doc}].", f"The fee is $15.00 ({doc})."):
        r = check_output(reply, ctx(doc))
        assert r.allowed, r.reasons


@pytest.mark.parametrize("doc", [GREEN, GENERAL, FEE_FREE])
def test_cited_document_never_retrieved_is_still_blocked(doc: str) -> None:
    r = check_output(f"The fee is $15.00 [doc:{doc}].", ctx("doc_other_001"))
    assert not r.allowed and doc in r.reasons[0]


def test_cited_unreviewed_document_is_still_blocked() -> None:
    r = check_output(f"The fee is $15.00 [doc:{GREEN}].", ctx(GREEN, reviewed=False))
    assert not r.allowed and "not reviewed" in r.reasons[0]


def test_every_document_id_in_the_knowledge_base_is_read_whole() -> None:
    ids = [p.stem for p in DOCS.glob("*.json")]
    assert len(ids) > 600
    assert [i for i in ids if _DOC_ID.findall(f"See [doc:{i}].") != [i]] == []
