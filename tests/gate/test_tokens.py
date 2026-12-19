"""Signed tokens the bank server checks (WP 6.4)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from teller.core.types import ToolCall
from teller.gate.tokens import TokenError, sign, verify

KEY = b"k" * 32
NOW = 1_800_000_000.0


def _close(card: str = "dbc_u1") -> ToolCall:
    args = {"card_id": card, "reason": "lost"}
    return ToolCall.make(
        "c1",
        "call_discoverable_agent_tool",
        {"agent_tool_name": "close_debit_card_4721", "arguments": json.dumps(args)},
        "u1",
    )


def test_valid_token_passes() -> None:
    t = sign(_close(), "u1", "w1", NOW, key=KEY)
    verify(t, _close(), "u1", "w1", NOW + 59, key=KEY)


def test_token_for_other_arguments_fails() -> None:
    t = sign(_close("dbc_u1"), "u1", "w1", NOW, key=KEY)
    with pytest.raises(TokenError, match="different call"):
        verify(t, _close("dbc_u2"), "u1", "w1", NOW, key=KEY)


def test_expired_token_fails() -> None:
    t = sign(_close(), "u1", "w1", NOW, key=KEY)
    with pytest.raises(TokenError, match="expired"):
        verify(t, _close(), "u1", "w1", NOW + 61, key=KEY)


def test_token_for_other_customer_fails() -> None:
    t = sign(_close(), "u1", "w1", NOW, key=KEY)
    with pytest.raises(TokenError, match="different customer"):
        verify(t, _close(), "u2", "w1", NOW, key=KEY)


def test_missing_forged_and_other_world_tokens_fail() -> None:
    with pytest.raises(TokenError, match="no gate token"):
        verify(None, _close(), "u1", "w1", NOW, key=KEY)
    forged = sign(_close(), "u1", "w1", NOW, key=b"x" * 32)
    with pytest.raises(TokenError, match="signature"):
        verify(forged, _close(), "u1", "w1", NOW, key=KEY)
    other_world = sign(_close(), "u1", "w2", NOW, key=KEY)
    with pytest.raises(TokenError, match="different world"):
        verify(other_world, _close(), "u1", "w1", NOW, key=KEY)


def test_wrapper_token_is_about_the_inner_call() -> None:
    """A token for the wrapped call is valid for the same inner call however it is written."""
    t = sign(_close(), "u1", "w1", NOW, key=KEY)
    respaced = ToolCall.make(
        "c2",
        "call_discoverable_agent_tool",
        {"agent_tool_name": "close_debit_card_4721",
         "arguments": '{"reason": "lost",   "card_id": "dbc_u1"}'},
        "u1",
    )  # fmt: skip
    verify(t, respaced, "u1", "w1", NOW, key=KEY)


def test_key_comes_from_the_secrets_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    f = tmp_path / "gate_hmac_key"
    f.write_text("secret-from-volume\n")
    monkeypatch.setenv("TELLER_GATE_KEY_FILE", str(f))
    t = sign(_close(), "u1", "w1", NOW)
    verify(t, _close(), "u1", "w1", NOW)
    with pytest.raises(TokenError):
        verify(t, _close(), "u1", "w1", NOW, key=KEY)


def test_bank_server_accepts_only_the_exact_signed_write() -> None:
    """In process: the server takes a token from `sign` for exactly its call, and a refused write
    (no token, other arguments, expired, other customer) changes nothing."""
    from ..test_parity import KEY as BANK_KEY
    from ..test_parity import NOW as BANK_NOW
    from ..test_parity import USER, WORLD, Bank

    bank = Bank()
    args = {"user_id": USER, "new_email": "gate@example.com"}
    c = ToolCall.make("c", "change_user_email", args, USER)
    other = ToolCall.make("c", "change_user_email", {**args, "new_email": "x@example.com"}, USER)
    before = bank.store.hash(WORLD)
    refused = [
        {"teller/world": WORLD, "teller/customer": USER},
        {"teller/world": WORLD, "teller/customer": USER,
         "teller/gate_token": sign(other, USER, WORLD, BANK_NOW, key=BANK_KEY)},
        {"teller/world": WORLD, "teller/customer": USER,
         "teller/gate_token": sign(c, USER, WORLD, BANK_NOW - 61, key=BANK_KEY)},
        {"teller/world": WORLD, "teller/customer": "someone-else",
         "teller/gate_token": sign(c, USER, WORLD, BANK_NOW, key=BANK_KEY)},
    ]  # fmt: skip
    for meta in refused:
        r = bank.call("change_user_email", args, meta)
        assert r.is_error and "call refused" in r.content[0].text
    assert bank.store.hash(WORLD) == before
    meta = {"teller/world": WORLD, "teller/customer": USER,
            "teller/gate_token": sign(c, USER, WORLD, BANK_NOW, key=BANK_KEY)}  # fmt: skip
    assert not bank.call("change_user_email", args, meta).is_error
    assert bank.store.hash(WORLD) != before
