"""Autonomy the customer controls: no setting skips an irreversible approval."""

from __future__ import annotations

import pytest

from teller.core.autonomy import (
    SETTINGS,
    after_change,
    needs_customer_confirmation,
    needs_operator_approval,
    normalize,
)
from teller.gate.rules import effective_class, load_rules

RULES = load_rules()


def test_no_setting_skips_irreversible_approval() -> None:
    irreversible = [r for r in RULES.values() if effective_class(r) == "irreversible"]
    assert irreversible
    for setting in (*SETTINGS, "ask", "act"):
        for rule in irreversible:
            assert needs_operator_approval(rule), rule.name
            assert needs_customer_confirmation(setting, rule), (setting, rule.name)


def test_reversible_follows_setting() -> None:
    freeze = RULES["freeze_debit_card_3892"]
    assert needs_customer_confirmation("ask_first", freeze)
    assert not needs_customer_confirmation("important", freeze)
    assert not needs_customer_confirmation("handle", freeze)
    assert not needs_operator_approval(freeze)
    assert after_change("important", freeze) == "report_with_undo"
    assert after_change("handle", freeze) == "summary"
    assert after_change("ask_first", freeze) == "none"


def test_reads_need_nothing() -> None:
    read = RULES["get_current_time"]
    for setting in SETTINGS:
        assert not needs_customer_confirmation(setting, read)
        assert after_change(setting, read) == "none"


def test_unknown_setting_refused() -> None:
    with pytest.raises(ValueError):
        normalize("yolo")
