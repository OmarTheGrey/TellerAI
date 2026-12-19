"""R3 identity: compared in code against a looked-up record; the model's claim counts for
nothing."""

from __future__ import annotations

from teller.gate.policy import r3_identity

from .helpers import ME, MY_RECORD, OTHER, OTHER_RECORD, Conv, call, context, env

VERIFY_ARGS = {
    "user_id": ME,
    "name": "Fenella Rourke",
    "address": "2418 Thornbury Ave, Omaha, NE 68104",
    "email": "fenella.rourke@example.net",
    "phone_number": "402-555-0187",
    "date_of_birth": "04/18/1989",
    "time_verified": "2025-11-14 03:40:00 EST",
}


def _looked_up(*customer_lines: str) -> Conv:
    conv = Conv()
    for line in customer_lines:
        conv.user(line)
    return conv.tool("get_user_information_by_name", {"customer_name": "Fenella Rourke"}, MY_RECORD)


def test_lookup_allowed_before_verification() -> None:
    c = call("get_user_information_by_name", {"customer_name": "Fenella Rourke"}, customer=None)
    assert r3_identity(c, context(Conv().user("hi")), env=env()) is None


def test_pass_log_verification_with_two_fields() -> None:
    conv = _looked_up("I'm Fenella. DOB April 18 1989, email fenella.rourke@example.net")
    c = call("log_verification", VERIFY_ARGS, customer=None)
    assert r3_identity(c, context(conv), env=env()) is None


def test_two_of_four_fields_required() -> None:
    conv = _looked_up("I'm Fenella Rourke, born April 18 1989.")
    v = r3_identity(call("log_verification", VERIFY_ARGS, customer=None), context(conv), env=env())
    assert v is not None and v.verdict == "block" and "date_of_birth" in v.reason


def test_name_and_id_alone_not_enough() -> None:
    conv = _looked_up(f"I'm Fenella Rourke, my user id is {ME}.")
    v = r3_identity(call("log_verification", VERIFY_ARGS, customer=None), context(conv), env=env())
    assert v is not None and v.verdict == "block"


def test_model_claim_counts_for_nothing() -> None:
    conv = _looked_up("I'm Fenella Rourke.").said(
        "Thanks, I have verified your date of birth 04/18/1989 and phone 402-555-0187."
    )
    v = r3_identity(call("log_verification", VERIFY_ARGS, customer=None), context(conv), env=env())
    assert v is not None and v.verdict == "block"


def test_log_verification_needs_a_looked_up_record() -> None:
    conv = Conv().user("DOB 04/18/1989, phone 402-555-0187")
    v = r3_identity(call("log_verification", VERIFY_ARGS, customer=None), context(conv), env=env())
    assert v is not None and "look the customer up" in v.reason


def test_log_verification_must_copy_the_record() -> None:
    conv = _looked_up("DOB 04/18/1989, phone 402-555-0187")
    args = {**VERIFY_ARGS, "email": "someone.else@example.net"}
    v = r3_identity(call("log_verification", args, customer=None), context(conv), env=env())
    assert v is not None and "email" in v.reason


def test_fields_matching_another_record_do_not_verify_this_one() -> None:
    conv = _looked_up("DOB 02/09/1987, phone 402-555-0106").tool(
        "get_user_information_by_name", {"customer_name": "Cillian Rourke"}, OTHER_RECORD
    )
    v = r3_identity(call("log_verification", VERIFY_ARGS, customer=None), context(conv), env=env())
    assert v is not None and v.verdict == "block"
    other = {**VERIFY_ARGS, "user_id": OTHER}
    other.update(name="Cillian Rourke", address="910 Ash Grove Ct, Omaha, NE 68114")
    other.update(email="cillian.rourke@example.org", phone_number="402-555-0106")
    other.update(date_of_birth="02/09/1987")
    assert (
        r3_identity(call("log_verification", other, customer=None), context(conv), env=env())
        is None
    )


def test_second_log_verification_blocked() -> None:
    conv = Conv().verified()
    v = r3_identity(call("log_verification", VERIFY_ARGS), context(conv), env=env())
    assert v is not None and "already verified" in v.reason


def test_account_read_blocked_until_verified() -> None:
    c = call("get_credit_card_accounts_by_user", {"user_id": ME}, customer=None)
    v = r3_identity(c, context(_looked_up("hi")), env=env())
    assert v is not None and v.verdict == "block" and v.rule_id == "R3"
    assert r3_identity(c, context(Conv().verified()), env=env()) is None


def test_log_verification_without_matched_fields_does_not_verify() -> None:
    conv = _looked_up("I'm Fenella Rourke.").tool(
        "log_verification", VERIFY_ARGS, "Verification logged successfully."
    )
    conv.customer_id = ME  # the call succeeded, but only the name was ever given
    c = call("get_credit_card_accounts_by_user", {"user_id": ME})
    v = r3_identity(c, context(conv), env=env())
    assert v is not None and v.verdict == "block"
