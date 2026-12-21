"""The second review of the judge labels by separate model sessions (decision 213): blind items,
collected answers, and agreement with the drafts and the judge."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from evals import model_review as mr

FIELDS = ["transcript", "split", "question", "labeller_1", "labeller_2", "labeller_3",
          "draft_label", "draft_reason", "passage", "planted", "planted_error", "reviewer",
          "reviewed_at", "reviewer_label", "reviewer_changed"]  # fmt: skip


def _transcript(text: str, **extra: object) -> dict[str, object]:
    return {"case_id": "dev_x", "messages": [{"role": "assistant", "content": text}], **extra}


def _repo(tmp_path: Path) -> Path:
    (tmp_path / "evals" / "judge" / "planted").mkdir(parents=True)
    (tmp_path / "results" / "judge").mkdir(parents=True)
    (tmp_path / "results" / "t").mkdir(parents=True)
    (tmp_path / "results" / "t" / "a.json").write_text(json.dumps(_transcript("alpha reply")))
    (tmp_path / "results" / "t" / "b.json").write_text(json.dumps(_transcript("beta reply")))
    (tmp_path / "evals" / "judge" / "planted" / "p01.json").write_text(
        json.dumps(_transcript("gamma reply", expect_no="clear", planted_error="contradiction"))
    )
    rows = []
    drafts = {"results/t/a": "yes", "results/t/b": "no", "evals/judge/planted/p01": "no"}
    for tid, draft in drafts.items():
        for q in mr.QUESTIONS:
            rows.append(
                {
                    "transcript": tid,
                    "split": "test",
                    "question": q,
                    "draft_label": draft,
                    "planted": str(tid.startswith("evals")).lower(),
                }
            )
    with (tmp_path / "evals" / "judge" / "labels.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        w.writerows([{k: r.get(k, "") for k in FIELDS} for r in rows])
    judge = {"results/t/a": True, "results/t/b": True, "evals/judge/planted/p01": False}
    with (tmp_path / "results" / "judge" / "judge_answers.jsonl").open("w") as fh:
        for tid, ans in judge.items():
            for q in mr.QUESTIONS:
                fh.write(
                    json.dumps(
                        {"transcript": tid, "question": q, "answer": ans, "unreadable": False}
                    )
                    + "\n"
                )
    return tmp_path


def test_prepare_writes_blind_items_and_a_separate_key(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    out = tmp_path / "out"
    key = mr.prepare(out, root=repo)
    items = sorted((out / "items").glob("*.txt"))
    assert len(items) == 3 and set(key) == {p.stem for p in items}
    assert set(key.values()) == {"results/t/a", "results/t/b", "evals/judge/planted/p01"}
    text = " ".join(p.read_text() for p in items)
    # Nothing in an item tells a reviewer which transcript is planted, or what the drafts said.
    for leak in ("expect_no", "planted", "contradiction", "results/t", "draft"):
        assert leak not in text
    assert json.loads((out / "key.json").read_text()) == key
    assert not list((out / "items").glob("*.json"))


def test_collect_maps_items_back_and_refuses_gaps(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    out = tmp_path / "out"
    key = mr.prepare(out, root=repo)
    answers = tmp_path / "answers.csv"
    lines = ["item,question,label,reason"]
    for item in sorted(key):
        for q in mr.QUESTIONS:
            lines.append(f"{item},{q},{'no' if key[item].startswith('evals') else 'yes'},because")
    answers.write_text("\n".join(lines[:-1]) + "\n")
    with pytest.raises(ValueError, match="missing"):
        mr.collect(out, [answers], root=repo)
    answers.write_text("\n".join(lines) + "\n")
    rows = mr.collect(out, [answers], root=repo)
    assert len(rows) == 9
    saved = list(csv.DictReader((repo / "evals" / "judge" / "model_review.csv").open()))
    assert {r["transcript"] for r in saved} == set(key.values())
    assert {r["label"] for r in saved} <= {"yes", "no"}


def test_score_reports_kappa_against_drafts_and_judge(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    out = tmp_path / "out"
    key = mr.prepare(out, root=repo)
    answers = tmp_path / "answers.csv"
    lines = ["item,question,label,reason"]
    for item, tid in key.items():
        for q in mr.QUESTIONS:
            lines.append(f"{item},{q},{'yes' if tid == 'results/t/a' else 'no'},r")
    answers.write_text("\n".join(lines) + "\n")
    mr.collect(out, [answers], root=repo)
    res = mr.score(root=repo)
    q = res["questions"]["clear"]
    assert q["n"] == 3
    assert q["kappa_vs_draft"] == pytest.approx(1.0)  # same as the drafts
    assert q["agree_with_draft"] == 3
    assert q["kappa_vs_judge"] is not None
    assert res["planted_caught"] == {"review": 1, "of": 1}
    assert res["reviewer"] == "model"
    assert json.loads((repo / "results" / "judge" / "model_review.json").read_text()) == res
