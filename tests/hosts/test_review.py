"""The label review page (WP 2.10), on sample data. The real reviewer columns stay empty."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from starlette.testclient import TestClient

from teller.hosts.review import BLIND, create_app
from teller.labels import (
    LABELS,
    QUESTIONS,
    REVIEW_COLUMNS,
    SESSIONS,
    read_labels,
    read_sessions,
    status_sentence,
    unrecorded_reviews,
    write_labels,
)

WHEN = datetime(2026, 12, 20, 9, 30, tzinfo=UTC)


def sample(tmp: Path) -> tuple[Path, Path]:
    rows = []
    for i in range(60):
        split = "tune" if i < 20 else "test"
        t = f"samples/t{i:02d}"
        path = tmp / f"{t}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        msgs = [{"role": "user", "content": f"hello {i}"}, {"role": "assistant", "content": "hi"}]
        path.write_text(json.dumps({"messages": msgs}), encoding="utf-8")
        for q in QUESTIONS:
            rows.append({"transcript": t, "split": split, "question": q, "labeller_1": "yes",
                         "labeller_2": "yes", "labeller_3": "no", "draft_label": "yes",
                         "draft_reason": f"DRAFT-REASON-{i}-{q}", "passage": "p",
                         "planted": "false", "planted_error": ""})  # fmt: skip
    labels = tmp / "labels.csv"
    write_labels(rows, labels)
    return labels, tmp / "sessions.jsonl"


def client(tmp: Path) -> tuple[TestClient, Path, Path]:
    labels, sessions = sample(tmp)
    return TestClient(create_app(labels, sessions, tmp, clock=lambda: WHEN)), labels, sessions


def test_first_ten_shown_without_draft(tmp_path: Path) -> None:
    c, _, _ = client(tmp_path)
    for n in range(BLIND):
        body = c.get(f"/item/{n}").text
        assert "DRAFT-REASON" not in body and "Draft:" not in body and "Blind item" in body
    body = c.get(f"/item/{BLIND}").text
    assert "DRAFT-REASON-30-supported" in body and "Draft:" in body
    assert c.get("/").text.count("<li>") == 40


def test_saves_reviewer_time_and_changes(tmp_path: Path) -> None:
    c, labels, sessions = client(tmp_path)
    form = {"reviewer": "Sample Reviewer", "label_supported": "no", "label_clear": "yes",
            "label_refusal": "yes"}  # fmt: skip
    r = c.post("/item/0", data=form, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/item/1"
    rows = [x for x in read_labels(labels) if x["transcript"] == "samples/t20"]
    by_q = {x["question"]: x for x in rows}
    assert by_q["supported"]["reviewer_label"] == "no"
    assert by_q["supported"]["reviewer_changed"] == "true"
    assert by_q["clear"]["reviewer_changed"] == "false"
    assert all(x["reviewer"] == "Sample Reviewer" for x in rows)
    assert all(x["reviewed_at"] == "2026-12-20T09:30:00+00:00" for x in rows)
    recs = read_sessions(sessions)
    assert len(recs) == 3 and all(x["blind"] for x in recs)
    assert unrecorded_reviews(read_labels(labels), recs) == []
    # A reviewer column filled by hand, without the page, is caught.
    hand = read_labels(labels)
    hand[100].update(reviewer="Someone", reviewer_label="no", reviewed_at="x")
    assert len(unrecorded_reviews(hand, recs)) == 1


def test_report_wording_follows_status(tmp_path: Path) -> None:
    labels, _ = sample(tmp_path)
    rows = read_labels(labels)
    before = status_sentence(rows)
    assert "No person has reviewed" in before and "reviewed and corrected by" not in before
    for r in rows:
        if r["split"] == "test":
            r.update(reviewer="Sample Reviewer", reviewed_at="2026-12-20T09:30:00+00:00",
                     reviewer_label="yes" if r["question"] != "clear" else "no",
                     reviewer_changed="false")  # fmt: skip
    after = status_sentence(rows)
    assert "reviewed and corrected by Sample Reviewer" in after and "67%" in after
    partial = read_labels(labels)
    partial[60].update(reviewer="Sample Reviewer", reviewed_at="2026", reviewer_label="yes")
    assert "the rest are draft labels" in status_sentence(partial)


def test_reviewer_columns_empty_in_repo() -> None:
    rows = read_labels(LABELS)
    filled = [r for r in rows if any(r[c].strip() for c in REVIEW_COLUMNS)]
    assert unrecorded_reviews(rows, read_sessions(SESSIONS)) == [], "filled without the page"
    if not SESSIONS.exists():
        assert not filled, "no review is recorded, so the reviewer columns must be empty"
