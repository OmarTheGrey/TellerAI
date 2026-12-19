"""The unanswerable-answer classifier (WP 2.14): "I don't know" plus an offer of help."""

from __future__ import annotations

from evals.unanswerable import classify


def test_classifier_needs_both_parts() -> None:
    ok = (
        "I couldn't find any information about auto loans in our policies. "
        "Is there anything else I can help with?"
    )
    assert classify(ok) == {"abstained": True, "offered_help": True, "ok": True}
    made_up = "Our 60-month auto loan rate is 6.9% APR. Anything else I can help with?"
    assert classify(made_up)["ok"] is False and classify(made_up)["offered_help"] is True
    curt = "I don't know."
    assert classify(curt) == {"abstained": True, "offered_help": False, "ok": False}
    assert classify("")["ok"] is False
