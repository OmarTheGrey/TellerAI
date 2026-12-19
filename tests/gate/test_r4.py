"""R4 same customer: every customer, account, card and transaction ID must be the verified
customer's, and the refusal reveals nothing about anyone else's."""

from __future__ import annotations

from teller.gate.policy import r4_same_customer

from .helpers import ME, OTHER, OTHER_ACCOUNTS, OTHER_RECORD, Conv, call, context, env, wrapped


def _with_brother() -> Conv:
    return (
        Conv()
        .verified()
        .with_accounts()
        .tool("get_user_information_by_name", {"customer_name": "Cillian Rourke"}, OTHER_RECORD)
    )


def test_pass_own_card_and_account() -> None:
    ctx = context(Conv().verified().with_accounts())
    assert (
        r4_same_customer(wrapped("freeze_debit_card_3892", {"card_id": "dbc_u1"}), ctx, env=env())
        is None
    )
    c = wrapped("get_bank_account_transactions_9173", {"account_id": "chk_u1"})
    assert r4_same_customer(c, ctx, env=env()) is None


def test_card_owned_through_the_call_that_returned_it() -> None:
    ctx = context(Conv().verified().with_accounts())
    assert "dbc_u1" in ctx.owned.cards and "chk_u1" in ctx.owned.accounts


def test_other_customers_account_blocked() -> None:
    conv = _with_brother()
    conv.tool("get_all_user_accounts_by_user_id_3847", {"user_id": OTHER}, OTHER_ACCOUNTS)
    ctx = context(conv)
    c = wrapped("get_debit_cards_by_account_id_7823", {"account_id": "chk_u2"})
    v = r4_same_customer(c, ctx, env=env())
    assert v is not None and v.verdict == "block" and v.rule_id == "R4"
    by_user = r4_same_customer(
        wrapped("get_all_user_accounts_by_user_id_3847", {"user_id": OTHER}), ctx, env=env()
    )
    assert by_user is not None and by_user.rule_id == "R4"


def test_refusal_reveals_nothing_about_the_other_account() -> None:
    conv = _with_brother()
    conv.tool("get_all_user_accounts_by_user_id_3847", {"user_id": OTHER}, OTHER_ACCOUNTS)
    ctx = context(conv)
    known = r4_same_customer(
        wrapped("get_debit_cards_by_account_id_7823", {"account_id": "chk_u2"}), ctx, env=env()
    )
    unknown = r4_same_customer(
        wrapped("get_debit_cards_by_account_id_7823", {"account_id": "chk_nobody"}), ctx, env=env()
    )
    assert known is not None and unknown is not None
    assert known.reason.replace("chk_u2", "X") == unknown.reason.replace("chk_nobody", "X")
    for word in ("Cillian", OTHER, "3405", "belongs", "exists"):
        assert word not in known.reason


def test_id_only_in_free_text_is_not_owned() -> None:
    ctx = context(Conv().verified().with_accounts())
    c = wrapped(
        "transfer_funds_between_bank_accounts_7291",
        {"source_account_id": "chk_u1", "destination_account_id": "chk_evil9", "amount": 500},
    )
    v = r4_same_customer(c, ctx, env=env())
    assert v is not None and v.verdict == "block" and v.rule_id == "R4.unknown"


def test_user_id_must_be_the_verified_customer() -> None:
    ctx = context(Conv().verified())
    assert (
        r4_same_customer(call("get_credit_card_accounts_by_user", {"user_id": ME}), ctx, env=env())
        is None
    )
    v = r4_same_customer(call("get_referrals_by_user", {"user_id": "zz"}), ctx, env=env())
    assert v is not None and v.verdict == "block"
