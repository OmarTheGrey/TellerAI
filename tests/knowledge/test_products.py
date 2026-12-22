"""A search that names a product also brings that product's own pages (decision 218). The keyword
search ranks pages that repeat "fee" above the one page that states the product's fee."""

from __future__ import annotations

import pytest

from teller.knowledge.products import named_products, product_pages
from teller.knowledge.search import kb_documents, with_product_pages


@pytest.mark.parametrize(
    ("query", "products"),
    [
        ("Gold Plus savings maintenance fee waiver", ["doc_savings_accounts_gold_plus_account"]),
        ("Gold Rewards Card annual fee", ["doc_credit_cards_gold_rewards_card"]),
        (
            "Business Gold Rewards Card annual fee",
            ["doc_business_credit_cards_business_gold_rewards_card"],
        ),
        ("Gold Plus Saver withdrawals", ["doc_business_savings_accounts_gold_plus_saver"]),
        ("close my Light Blue account", ["doc_checking_accounts_light_blue_account"]),
        ("Green savings account interest", ["doc_savings_accounts_green_account_(savings)"]),
        ("Crypto-Cash Back card bonus", ["doc_credit_cards_crypto-cash_back"]),
        ("how do I reset my PIN", []),
        ("transfer to human agent reason codes", []),
    ],
)
def test_the_product_named_in_a_query(query: str, products: list[str]) -> None:
    assert named_products(query) == products


def test_two_products_in_one_query_are_both_found() -> None:
    q = "Bluest Account checking linked Bronze Savings APY boost"
    assert named_products(q) == [
        "doc_checking_accounts_bluest_account",
        "doc_savings_accounts_bronze_account",
    ]


def test_an_ambiguous_colour_brings_no_pages() -> None:
    assert named_products("gold") == []


def test_every_product_is_found_by_its_own_name() -> None:
    from teller.knowledge.products import catalogue

    missed = [p.slug for p in catalogue() if p.slug not in named_products(p.full_name)]
    assert missed == []


def test_product_pages_are_the_whole_documents() -> None:
    pages = product_pages("doc_savings_accounts_gold_plus_account")
    assert len(pages) == 9
    assert any("minimum balance requirement is $25,000" in p.content for p in pages)


LISTING = """1. Internal: Closing
   ID: doc_a_001
   Score: 9.1
   Content: ## Steps

1. Verify the balance.
2. Close the account.

2. Second
   ID: doc_b_002
   Score: 3.0
   Content: Plain text.


[Timing: retrieval=1ms, reranking=0ms, total=1ms]"""


def test_numbered_steps_stay_inside_their_document() -> None:
    docs = kb_documents(LISTING)
    assert [d["id"] for d in docs] == ["doc_a_001", "doc_b_002"]
    assert "2. Close the account." in docs[0]["content"]
    assert docs[1]["content"] == "Plain text."


def test_pages_join_the_results_once_a_conversation() -> None:
    found = [{"id": "doc_x", "title": "X", "content": "x"}]
    seen: set[str] = set()
    first = with_product_pages("Gold Plus savings fee", found, seen)
    assert first[0]["id"] == "doc_x" and len(first) == 10
    assert len({d["id"] for d in first}) == len(first)
    again = with_product_pages("Gold Plus savings minimum balance", found, seen)
    assert [d["id"] for d in again] == ["doc_x"]
