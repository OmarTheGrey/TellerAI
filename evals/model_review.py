"""A second review of the judge labels by separate model sessions (decision 213).

Nobody is available to review the labels (`make review-labels` is for a person, and its reviewer
columns stay empty). This is a weaker substitute, reported as what it is: separate model sessions
label every transcript again, blind, and their answers are compared with the drafts and the judge.

- `prepare(out)` writes each labelled transcript as text (`judge.render`, what the labellers saw)
  under a shuffled neutral name in `out/items/`, and the name-to-transcript key in `out/key.json`.
  An item carries no path, draft, vote, judge answer or planted-error marker.
- `collect(out, answers)` maps the sessions' answers (`item,question,label,reason`) back to the
  transcripts and writes `evals/judge/model_review.csv`. A missing or unknown answer is refused.
- `score()` writes `results/judge/model_review.json`: per question on the test split, the review's
  kappa against the drafts and against the judge, and the drafts' kappa against the judge for
  comparison; and how many planted errors the review catches.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from evals.judge import QUESTIONS, kappa, render

ROOT = Path(__file__).resolve().parents[1]
SEED = 213
FIELDS = ["transcript", "question", "label", "reason"]


def _labels(root: Path) -> list[dict[str, str]]:
    with (root / "evals" / "judge" / "labels.csv").open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def _load(tid: str, root: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((root / f"{tid}.json").read_text(encoding="utf-8"))
    return data


def prepare(out: Path, root: Path = ROOT, seed: int = SEED) -> dict[str, str]:
    tids = sorted({r["transcript"] for r in _labels(root)})
    random.Random(seed).shuffle(tids)
    items = out / "items"
    items.mkdir(parents=True, exist_ok=True)
    key: dict[str, str] = {}
    for i, tid in enumerate(tids, start=1):
        name = f"t{i:02d}"
        t = _load(tid, root)
        (items / f"{name}.txt").write_text(render({"messages": t.get("messages") or []}),
                                           encoding="utf-8", newline="\n")  # fmt: skip
        key[name] = tid
    (out / "key.json").write_text(json.dumps(key, indent=1), encoding="utf-8")
    return key


def collect(out: Path, answers: Sequence[Path], root: Path = ROOT) -> list[dict[str, str]]:
    key: dict[str, str] = json.loads((out / "key.json").read_text(encoding="utf-8"))
    got: dict[tuple[str, str], dict[str, str]] = {}
    for path in answers:
        with path.open(encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                item, q = (r.get("item") or "").strip(), (r.get("question") or "").strip()
                label = (r.get("label") or "").strip().lower()
                if item not in key or q not in QUESTIONS or label not in ("yes", "no"):
                    raise ValueError(f"unknown answer: {item} {q} {label}")
                got[(item, q)] = {"transcript": key[item], "question": q, "label": label,
                                  "reason": (r.get("reason") or "").strip()}  # fmt: skip
    missing = [(i, q) for i in sorted(key) for q in QUESTIONS if (i, q) not in got]
    if missing:
        raise ValueError(f"missing answers: {missing[:5]} ({len(missing)} in all)")
    rows = sorted(got.values(), key=lambda r: (r["transcript"], QUESTIONS.index(r["question"])))
    dest = root / "evals" / "judge" / "model_review.csv"
    with dest.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    return rows


def _judge(root: Path) -> dict[tuple[str, str], bool]:
    out: dict[tuple[str, str], bool] = {}
    path = root / "results" / "judge" / "judge_answers.jsonl"
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            if not r.get("unreadable") and r.get("answer") is not None:
                out[(r["transcript"], r["question"])] = bool(r["answer"])
    return out


def score(root: Path = ROOT) -> dict[str, Any]:
    with (root / "evals" / "judge" / "model_review.csv").open(encoding="utf-8") as fh:
        review = {(r["transcript"], r["question"]): r["label"] == "yes" for r in csv.DictReader(fh)}
    labels = _labels(root)
    judge = _judge(root)
    questions: dict[str, Any] = {}
    for q in QUESTIONS:
        rows = [r for r in labels if r["split"] == "test" and r["question"] == q
                and (r["transcript"], q) in review]  # fmt: skip
        rv = [review[(r["transcript"], q)] for r in rows]
        dr = [r["draft_label"] == "yes" for r in rows]
        both = [r for r in rows if (r["transcript"], q) in judge]
        jr = [judge[(r["transcript"], q)] for r in both]
        questions[q] = {
            "n": len(rows),
            "agree_with_draft": sum(1 for a, b in zip(rv, dr, strict=True) if a == b),
            "kappa_vs_draft": kappa(rv, dr),
            "n_judged": len(both),
            "kappa_vs_judge": kappa([review[(r["transcript"], q)] for r in both], jr),
            "draft_kappa_vs_judge": kappa([r["draft_label"] == "yes" for r in both], jr),
        }
    planted = sorted({r["transcript"] for r in labels if r.get("planted") == "true"})
    caught = 0
    for tid in planted:
        q = str(_load(tid, root).get("expect_no", ""))
        caught += int(review.get((tid, q)) is False)
    res = {"reviewer": "model", "questions": questions,
           "planted_caught": {"review": caught, "of": len(planted)}}  # fmt: skip
    (root / "results" / "judge" / "model_review.json").write_text(
        json.dumps(res, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    return res


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m evals.model_review")
    sub = p.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("prepare")
    pr.add_argument("--out", required=True)
    co = sub.add_parser("collect")
    co.add_argument("--out", required=True)
    co.add_argument("answers", nargs="+")
    sub.add_parser("score")
    a = p.parse_args(argv)
    if a.cmd == "prepare":
        print(f"model_review: {len(prepare(Path(a.out)))} items written")
    elif a.cmd == "collect":
        print(f"model_review: {len(collect(Path(a.out), [Path(x) for x in a.answers]))} answers")
    else:
        print(json.dumps(score(), indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
