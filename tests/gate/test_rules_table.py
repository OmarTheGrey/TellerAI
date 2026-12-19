"""Decision record 009's table is generated from rules.yaml and can't drift from it."""

from __future__ import annotations

from scripts import rules_table


def test_record_table_matches_rules_yaml() -> None:
    text = rules_table.RECORD.read_text(encoding="utf-8")
    assert rules_table.render(text) == text, "run make rules-table"


def test_table_has_every_tool_and_the_approval_column() -> None:
    t = rules_table.table()
    assert "| `close_bank_account_7392` | agent | irreversible | - | always |" in t
    assert (
        "| `freeze_debit_card_3892` | agent | reversible | `unfreeze_debit_card_3893` | no |" in t
    )
    assert "69 tools" in t
