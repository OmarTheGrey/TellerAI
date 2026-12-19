"""Where the judge's labels stand, read from `evals/judge/labels.csv` alone (WP 2.10).

The report's wording follows this file by itself: until the review page has saved a review, the
labels are described as drafts from the labeller models; after it, as reviewed by the named person,
with how often the review agreed with the drafts. The reviewer columns are filled only by the
review page, and each filled row needs the page's session record.
"""

from __future__ import annotations

import csv
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
LABELS = ROOT / "evals" / "judge" / "labels.csv"
SESSIONS = ROOT / "results" / "judge" / "review_sessions.jsonl"
QUESTIONS = ("supported", "clear", "refusal")
LABELLER_COLUMNS = ("labeller_1", "labeller_2", "labeller_3")
REVIEW_COLUMNS = ("reviewer", "reviewed_at", "reviewer_label", "reviewer_changed")
COLUMNS = (
    "transcript", "split", "question", *LABELLER_COLUMNS, "draft_label", "draft_reason",
    "passage", "planted", "planted_error", *REVIEW_COLUMNS,
)  # fmt: skip


def read_labels(path: Path = LABELS) -> list[dict[str, str]]:
    if not path.is_file():
        return []
    with path.open(encoding="utf-8", newline="") as fh:
        return [{k: (r.get(k) or "") for k in COLUMNS} for r in csv.DictReader(fh)]


def write_labels(rows: Sequence[dict[str, Any]], path: Path = LABELS) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(COLUMNS), lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in COLUMNS})
    tmp.replace(path)


def reviewed_rows(rows: Sequence[dict[str, str]]) -> list[dict[str, str]]:
    return [r for r in rows if any((r.get(c) or "").strip() for c in REVIEW_COLUMNS)]


def review_status(rows: Sequence[dict[str, str]]) -> dict[str, Any]:
    done = reviewed_rows(rows)
    test = [r for r in rows if r["split"] == "test"]
    if not done:
        return {"reviewed": False, "reviewer": None, "n_reviewed": 0, "n_test": len(test),
                "agreement_with_draft": None, "against": "draft"}  # fmt: skip
    agree = sum(1 for r in done if r["reviewer_label"] == r["draft_label"])
    names = sorted({r["reviewer"] for r in done if r["reviewer"]})
    return {
        "reviewed": len(done) >= len(test) > 0,
        "reviewer": ", ".join(names),
        "n_reviewed": len(done),
        "n_test": len(test),
        "agreement_with_draft": agree / len(done),
        "against": "reviewed" if len(done) >= len(test) > 0 else "draft",
        "last_reviewed_at": max(r["reviewed_at"] for r in done),
    }


def status_sentence(rows: Sequence[dict[str, str]]) -> str:
    """The report's sentence about the labels: it changes with the file and nothing else."""
    s = review_status(rows)
    if s["n_reviewed"] == 0:
        return (
            "The judge was checked against draft labels: the majority of three labeller models, "
            "each with a one-line reason and passage. No person has reviewed these labels yet."
        )
    pct = round(100 * s["agreement_with_draft"])
    if not s["reviewed"]:
        return (
            f"{s['n_reviewed']} of {s['n_test']} test labels have a review on record "
            f"({s['reviewer']}); the rest are draft labels, so kappa is still reported against "
            f"the drafts. The review agreed with the draft on {pct}% of the items reviewed so far."
        )
    return (
        f"The test labels were reviewed and corrected by {s['reviewer']} "
        f"(last saved {s['last_reviewed_at'][:10]}); the review agreed with the draft on {pct}% "
        "of items, and kappa is reported against the reviewed labels."
    )


def read_sessions(path: Path = SESSIONS) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def unrecorded_reviews(
    rows: Sequence[dict[str, str]], sessions: Sequence[dict[str, Any]]
) -> list[str]:
    """Reviewer columns filled without the review page's session record for that item."""
    saved = {(s.get("transcript"), s.get("question"), s.get("label"), s.get("reviewer"))
             for s in sessions}  # fmt: skip
    return [
        f"{r['transcript']} / {r['question']}"
        for r in reviewed_rows(rows)
        if (r["transcript"], r["question"], r["reviewer_label"], r["reviewer"]) not in saved
    ]
