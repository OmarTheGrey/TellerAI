"""The retrieval query set (WP 4.1; C6.b): 50 queries with answer keys, 15 to tune and 35 to test,
at least 10 Arabic or mixed, each kept only if the query-checker agent's independent answer agrees.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from evals.catalog import document_ids
from evals.retrieval import build

ARABIC = re.compile(r"[؀-ۿ]")


def test_50_queries() -> None:
    qs = build.load(build.QUERIES)
    assert len(qs) == 50
    assert len({q["id"] for q in qs}) == 50
    docs = document_ids()
    for q in qs:
        assert q["text"].strip(), q["id"]
        assert q["gold"], f"{q['id']} has no answer key"
        missing = [d for d in q["gold"] if d not in docs]
        assert not missing, f"{q['id']}: unknown documents {missing}"


def test_split_15_and_35() -> None:
    qs = build.load(build.QUERIES)
    assert sum(q["split"] == "tune" for q in qs) == 15
    assert sum(q["split"] == "test" for q in qs) == 35


def test_at_least_10_arabic_or_mixed() -> None:
    qs = build.load(build.QUERIES)
    arabic = [q for q in qs if q["lang"] in ("ar", "mixed")]
    assert len(arabic) >= 10
    for q in arabic:
        assert ARABIC.search(q["text"]), f"{q['id']} is marked {q['lang']} but has no Arabic"
    for q in qs:
        if q["lang"] == "en":
            assert not ARABIC.search(q["text"]), q["id"]
    # Both splits have Arabic, so the tuning can't ignore it and the report can show it.
    assert {q["split"] for q in arabic} == {"tune", "test"}


def test_check_file_has_no_answer_key() -> None:
    """What the checker reads: IDs and text only, nothing that names a document."""
    lines = build.load(build.CHECK_QUERIES)
    every = build.load(build.QUERIES) + build.load(build.SPARES)
    assert {q["id"] for q in lines} == {q["id"] for q in every}
    for q in lines:
        assert set(q) == {"id", "text"}, q
        assert "doc_" not in q["text"]
    # The file is what prepare() writes now: rerunning it changes nothing.
    assert build.check_lines(every) == lines


def test_spares_are_marked_and_keyed() -> None:
    docs = document_ids()
    for s in build.load(build.SPARES):
        assert s["split"] == "spare" and s["gold"] and set(s["gold"]) <= docs


@pytest.mark.skipif(
    not build.ANSWERS.exists(),
    reason="the query-checker agent has not run yet (make query-check, run by the orchestrator)",
)
def test_every_query_agreed_by_checker() -> None:
    report = json.loads(build.AGREEMENT.read_text(encoding="utf-8"))
    answers = {a["id"]: a for a in build.load(build.ANSWERS)}
    for q in build.load(build.QUERIES):
        assert q["id"] in answers, f"{q['id']}: no checker answer"
        assert build.agrees(q, answers[q["id"]]), f"{q['id']}: checker disagrees"
        assert report["queries"][q["id"]]["agreed"] is True


# --- the agreement rule and the replacement of a disagreed query, on sample data ----------------


def test_agreement_needs_a_shared_document() -> None:
    q = {"id": "q1", "gold": ["doc_a", "doc_b"]}
    assert build.agrees(q, {"id": "q1", "doc_ids": ["doc_b", "doc_c"]})
    assert not build.agrees(q, {"id": "q1", "doc_ids": ["doc_c"]})
    assert not build.agrees(q, {"id": "q1", "doc_ids": []})


def _q(i: str, split: str, gold: str, lang: str = "en") -> dict[str, object]:
    return {"id": i, "split": split, "lang": lang, "text": f"text {i}", "gold": [gold]}


def test_disagreed_query_is_replaced_by_an_agreed_spare(tmp_path: Path) -> None:
    queries = [_q("q1", "tune", "doc_1"), _q("q2", "test", "doc_2")]
    spares = [_q("s1", "spare", "doc_s1"), _q("s2", "spare", "doc_s2")]
    answers = [
        {"id": "q1", "doc_ids": ["doc_1"], "reason": "r"},
        {"id": "q2", "doc_ids": ["doc_9"], "reason": "r"},
        {"id": "s1", "doc_ids": ["doc_0"], "reason": "r"},
        {"id": "s2", "doc_ids": ["doc_s2"], "reason": "r"},
    ]
    final, report = build.decide(queries, spares, answers)
    assert [q["id"] for q in final] == ["q1", "s2"]
    assert final[1]["split"] == "test"
    assert report["queries"]["q2"] == {"agreed": False, "replaced_by": "s2",
                                       "gold": ["doc_2"], "checker": ["doc_9"]}  # fmt: skip
    assert report["agreed"] == 2 and report["needed"] == 2


def test_too_few_agreed_is_reported_not_hidden() -> None:
    queries = [_q("q1", "tune", "doc_1")]
    final, report = build.decide(queries, [], [{"id": "q1", "doc_ids": ["x"], "reason": "r"}])
    assert final == [] and report["agreed"] == 0 and report["short"] == 1
