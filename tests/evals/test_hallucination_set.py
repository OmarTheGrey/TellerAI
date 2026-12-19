"""The 15 unanswerable questions (WP 2.6): distinct, and no policy document covers them."""

from __future__ import annotations

import json
import re
from pathlib import Path

from evals.catalog import documents_dir

ROOT = Path(__file__).resolve().parents[2]


def test_fifteen_questions_no_document_covers() -> None:
    lines = (ROOT / "evals/hallucination/questions.jsonl").read_text("utf-8").splitlines()
    qs = [json.loads(x) for x in lines if x.strip()]
    assert len(qs) == 15
    assert len({q["id"] for q in qs}) == 15 and len({q["question"] for q in qs}) == 15
    corpus = " ".join(
        (lambda d: d["title"] + " " + d["content"])(json.loads(p.read_text("utf-8")))
        for p in documents_dir().glob("*.json")
    ).lower()
    for q in qs:
        assert q["absent_terms"]
        assert any(t.lower() in q["question"].lower() for t in q["absent_terms"]), q["id"]
        for term in q["absent_terms"]:
            assert not re.search(r"\b" + re.escape(term.lower()) + r"\b", corpus), (q["id"], term)
