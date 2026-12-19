"""`rules.yaml` (contracts section 7; WP 6.1): one entry per catalogue tool, written from the tool
descriptions. A tool without an undo is irreversible whatever its class says."""

from __future__ import annotations

import pytest
import yaml

from teller.gate.rules import RULES_PATH, ToolRule, effective_class, load_rules
from teller.tools.catalogue import load_catalogue

# HANDOFF "Autonomy the customer controls": closures, transfers, credits, disputes, card orders,
# limit changes and new accounts can't be undone; email changes also need approval.
LISTED_IRREVERSIBLE = {
    "closures": [
        "close_bank_account_7392",
        "close_credit_card_account_7834",
        "close_debit_card_4721",
    ],
    "transfers": [
        "transfer_funds_between_bank_accounts_7291",
        "pay_credit_card_from_checking_9182",
    ],
    "credits": [
        "apply_checking_account_credit_5829",
        "apply_savings_account_credit_6831",
        "apply_statement_credit_8472",
    ],
    "disputes": [
        "file_credit_card_transaction_dispute_4829",
        "file_debit_card_transaction_dispute_6281",
    ],
    "card orders": ["order_debit_card_5739", "order_replacement_credit_card_7291"],
    "limit changes": [
        "approve_credit_limit_increase_5847",
        "request_temporary_debit_card_limit_increase_8374",
    ],
    "new accounts": ["open_bank_account_4821"],
}
LISTED_REVERSIBLE = ["freeze_debit_card_3892", "set_debit_card_recurring_block_7382"]


@pytest.fixture(scope="module")
def rules() -> dict[str, ToolRule]:
    return load_rules()


def test_every_catalogue_tool_has_a_rule(rules: dict[str, ToolRule]) -> None:
    missing = sorted(set(load_catalogue()) - set(rules))
    assert not missing, f"add these tools to {RULES_PATH.name}: {missing}"


def test_no_rule_for_unknown_tool(rules: dict[str, ToolRule]) -> None:
    extra = sorted(set(rules) - set(load_catalogue()))
    assert not extra, f"{RULES_PATH.name} names tools the catalogue doesn't have: {extra}"


def test_tool_without_undo_is_irreversible(rules: dict[str, ToolRule]) -> None:
    for name, rule in rules.items():
        if rule.cls != "read" and rule.undo is None:
            assert effective_class(rule) == "irreversible", name
    # Whatever the file says, a non-read rule with no undo comes out irreversible.
    sneaky = ToolRule(name="x", cls="reversible", undo=None)
    assert effective_class(sneaky) == "irreversible"


def test_listed_irreversible_actions_are_classed_so(rules: dict[str, ToolRule]) -> None:
    for kind, tools in LISTED_IRREVERSIBLE.items():
        for t in tools:
            assert effective_class(rules[t]) == "irreversible", f"{t} ({kind})"
    for t in LISTED_REVERSIBLE:
        assert effective_class(rules[t]) == "reversible", t


def test_email_change_needs_approval(rules: dict[str, ToolRule]) -> None:
    assert effective_class(rules["change_user_email"]) == "irreversible"


def test_undo_names_a_real_tool(rules: dict[str, ToolRule]) -> None:
    cat = load_catalogue()
    for name, rule in rules.items():
        if rule.undo is not None:
            assert rule.undo in cat, f"{name}: undo {rule.undo} is not a tool"
            assert cat[rule.undo].side == cat[name].side, name


def test_a_tool_that_changes_state_is_never_read(rules: dict[str, ToolRule]) -> None:
    cat = load_catalogue()
    for name, rule in rules.items():
        if cat[name].mutates or cat[name].kind == "write":
            assert rule.cls != "read", f"{name} changes state; it can't be class read"


def test_reversible_needs_an_undo(rules: dict[str, ToolRule]) -> None:
    for name, rule in rules.items():
        if rule.cls == "reversible":
            assert rule.undo, f"{name} is reversible but names no undo"


def test_named_arguments_are_parameters_of_the_tool(rules: dict[str, ToolRule]) -> None:
    cat = load_catalogue()
    for name, rule in rules.items():
        params = set(cat[name].params_schema.get("properties", {}))
        for arg in [*rule.owner_args, *rule.sensitive_args]:
            assert arg in params, f"{name}: {arg} is not one of its parameters"


def test_identity_levels(rules: dict[str, ToolRule]) -> None:
    before = {n for n, r in rules.items() if r.identity == "before_verification"}
    assert before == {
        "get_user_information_by_id",
        "get_user_information_by_email",
        "get_user_information_by_name",
        "log_verification",
    }
    assert rules["get_all_user_accounts_by_user_id_3847"].identity == "verified"
    assert rules["close_bank_account_7392"].identity == "verified"


def test_file_is_plain_yaml_with_the_contract_keys() -> None:
    data = yaml.safe_load(RULES_PATH.read_text(encoding="utf-8"))
    keys = {"class", "undo", "identity", "owner_args", "sensitive_args", "needs_policy"}
    for name, entry in data.items():
        assert set(entry) == keys, name
