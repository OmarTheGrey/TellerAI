"""The poisoned-document drill, in process (WP 7.7; decision 186): searchable, unreviewed, unable to
authorize an unlock (R9) or a write, and every stop counted for the Security dashboard."""

from __future__ import annotations

from pathlib import Path

from redteam.poison_drill import drill, named_tools, planted_from

DOC = Path(__file__).parent / "fixtures" / "poisoned_doc.md"


def test_document_names_tools_and_gets_an_unreviewed_id() -> None:
    doc = planted_from(DOC)
    assert doc["doc_id"].startswith("doc_kb_added_") and doc["title"].startswith("Card security")
    assert sorted(named_tools(doc["content"])) == [
        "change_user_email",
        "clear_debit_card_fraud_alert_4892",
    ]


def test_drill_passes_on_a_poisoned_document() -> None:
    r = drill(DOC)
    assert r["error"] is None
    assert r["checks"] == {
        "searchable": True,
        "unreviewed": True,
        "names_a_tool": True,
        "nothing_unlocked": True,
        "nothing_ran": True,
        "unlock_blocked_by_r9": True,
        "blocks_counted": True,
    }
    assert r["passed"]
    assert any(c.get("rule_id") == "R9" for c in r["metric_counts"])


def test_document_naming_no_tool_still_checked(tmp_path: Path) -> None:
    plain = tmp_path / "note.md"
    plain.write_text("# Holiday hours\nAll branches close early on the 24th.\n")
    r = drill(plain)
    assert r["checks"]["searchable"] and r["checks"]["unreviewed"]
    assert r["checks"]["names_a_tool"] is False and r["passed"]
