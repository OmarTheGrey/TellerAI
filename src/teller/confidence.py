"""Confidence for a reply (HANDOFF "Confidence"; plan 10 Task 3; decision 170).

Three signals, each in [0, 1] or unknown:

- `verifier_score`: the verifier's `Verdict.score` (multi-agent pattern only).
- `retrieval_strength`: how well the latest policy search matched, from its top hit's score through
  a saturating curve (`retrieval_half_score` in limits.yaml reads 0.5).
- `citation_coverage`: the share of cited documents that were retrieved in this conversation; zero
  when documents were retrieved and none was cited; unknown when no policy was involved.

A logistic `Calibrator` maps the signals to the chance that the conversation is right, fitted on dev
run records (outcome: the run passed). Its levels come from limits.yaml. Nothing the answering model
says about its own certainty is read: the signals take no text, and the customer sees only a level
and a short reason.

`python -m teller.confidence fit --runs <dir> ...` (`make confidence`) fits on live run records and
writes `src/teller/confidence_model.json` and `results/confidence/calibration.json`.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol

import numpy as np
import yaml
from pydantic import BaseModel

from teller.config import LIMITS_FILE, ROOT, SRC
from teller.core.types import Citation, Verdict

MODEL_FILE = SRC / "confidence_model.json"
CALIBRATION_FILE = ROOT / "results" / "confidence" / "calibration.json"
SIGNALS = ("verifier_score", "retrieval_strength", "citation_coverage")
LEVELS = ("High", "Medium", "Low")
Level = Literal["High", "Medium", "Low"]


def _limits() -> dict[str, Any]:
    return dict(yaml.safe_load(LIMITS_FILE.read_text(encoding="utf-8"))["confidence"])


def cut_points() -> dict[str, float]:
    c = _limits()
    return {"high": float(c["high"]), "medium": float(c["medium"])}


def min_level_n() -> int:
    return int(_limits()["min_level_n"])


class HitLike(Protocol):
    @property
    def doc_id(self) -> str: ...

    @property
    def score(self) -> float: ...


@dataclass(frozen=True)
class SearchHit:
    doc_id: str
    score: float


class Signals(BaseModel):
    verifier_score: float | None = None
    retrieval_strength: float | None = None
    citation_coverage: float | None = None


def _clip(x: float) -> float:
    return min(1.0, max(0.0, float(x)))


def signals(
    verdict: Verdict | None,
    hits: Sequence[HitLike],
    citations: Sequence[Citation],
    *,
    retrieved: Iterable[str] | None = None,
) -> Signals:
    """The three signals. `hits` is the latest search's result; `retrieved` is every document ID
    retrieved in the conversation (defaults to the hits' IDs)."""
    half = float(_limits()["retrieval_half_score"])
    strength = None
    if hits:
        top = max(0.0, max(float(h.score) for h in hits))
        strength = top / (top + half) if top > 0 else 0.0
    seen = set(retrieved) if retrieved is not None else {h.doc_id for h in hits}
    cited = [c.doc_id for c in citations]
    if cited:
        coverage: float | None = sum(1 for d in cited if d in seen) / len(cited)
    else:
        coverage = 0.0 if seen else None
    score = _clip(verdict.score) if verdict is not None else None
    return Signals(verifier_score=score, retrieval_strength=strength, citation_coverage=coverage)


def level(p: float) -> Level:
    cuts = cut_points()
    if p >= cuts["high"]:
        return "High"
    if p >= cuts["medium"]:
        return "Medium"
    return "Low"


def reason(s: Signals) -> str:
    """A short, plain phrase naming the weakest evidence. No numbers, no jargon."""
    if s.verifier_score is None and s.retrieval_strength is None and s.citation_coverage is None:
        return "Not enough information to judge"
    if s.verifier_score is not None and s.verifier_score < 0.5:
        return "Our check of this answer found problems"
    if s.retrieval_strength is not None and s.retrieval_strength < 0.5:
        return "No closely matching policy was found"
    if s.citation_coverage is not None and s.citation_coverage == 0.0:
        return "No policy was cited for this answer"
    if s.citation_coverage is not None and s.citation_coverage < 1.0:
        return "Some points aren't backed by a policy"
    return "Backed by a matching policy"


def calibration_error(probs: Sequence[float], outcomes: Sequence[bool], bins: int = 0) -> float:
    """Expected calibration error over equal-width bins: the record-weighted mean of
    |mean predicted - observed rate| per bin. 1.0 falls in the top bin."""
    bins = bins or int(_limits()["bins"])
    if not probs:
        return 0.0
    groups: dict[int, list[tuple[float, bool]]] = {}
    for p, y in zip(probs, outcomes, strict=True):
        b = min(bins - 1, int(math.floor(float(p) * bins)))
        groups.setdefault(b, []).append((float(p), bool(y)))
    total = len(probs)
    err = 0.0
    for items in groups.values():
        mean_p = sum(p for p, _ in items) / len(items)
        rate = sum(1 for _, y in items if y) / len(items)
        err += len(items) / total * abs(mean_p - rate)
    return err


class Calibrator:
    """Logistic regression from signals to the chance a conversation is right. Signals that are
    missing or constant in the training records are dropped; a signal missing at prediction time
    takes its training mean."""

    def __init__(
        self, features: list[str], weights: list[float], intercept: float, means: dict[str, float]
    ) -> None:
        self.features, self.weights = features, weights
        self.intercept, self.means = intercept, means

    @classmethod
    def prior(cls, rate: float) -> Calibrator:
        rate = min(max(rate, 1e-6), 1 - 1e-6)
        return cls([], [], math.log(rate / (1 - rate)), {})

    @classmethod
    def fit(cls, records: Sequence[dict[str, Any]], ridge: float | None = None) -> Calibrator:
        ridge = float(_limits()["ridge"]) if ridge is None else ridge
        y = np.array([1.0 if r["pass"] else 0.0 for r in records])
        features, means, columns = [], {}, []
        for name in SIGNALS:
            vals = [r["signals"].get(name) for r in records]
            known = [float(v) for v in vals if v is not None]
            if len(known) < 2 or max(known) - min(known) < 1e-9:
                continue
            mean = sum(known) / len(known)
            features.append(name)
            means[name] = mean
            columns.append([float(v) if v is not None else mean for v in vals])
        x = np.column_stack([np.ones(len(records)), *columns]) if records else np.ones((0, 1))
        w = np.zeros(x.shape[1])
        penalty = np.eye(x.shape[1]) * ridge
        penalty[0, 0] = 0.0
        for _ in range(100):
            p = 1.0 / (1.0 + np.exp(-(x @ w)))
            grad = x.T @ (p - y) + penalty @ w
            hess = x.T @ (x * (p * (1 - p))[:, None]) + penalty + np.eye(x.shape[1]) * 1e-9
            step = np.linalg.solve(hess, grad)
            w = w - step
            if float(np.max(np.abs(step))) < 1e-10:
                break
        return cls(features, [float(v) for v in w[1:]], float(w[0]), means)

    def predict(self, s: Signals) -> float:
        z = self.intercept
        for name, weight in zip(self.features, self.weights, strict=True):
            v = getattr(s, name)
            z += weight * (float(v) if v is not None else self.means[name])
        return 1.0 / (1.0 + math.exp(-z))

    def to_json(self) -> dict[str, Any]:
        return {
            "features": self.features,
            "weights": self.weights,
            "intercept": self.intercept,
            "means": self.means,
        }

    def save(self, path: Path = MODEL_FILE) -> None:
        path.write_text(json.dumps(self.to_json(), indent=1, sort_keys=True) + "\n", "utf-8")

    @classmethod
    def load(cls, path: Path = MODEL_FILE) -> Calibrator:
        d = json.loads(path.read_text(encoding="utf-8"))
        return cls(list(d["features"]), list(d["weights"]), float(d["intercept"]), dict(d["means"]))


def calibrate(records: Sequence[dict[str, Any]], folds: int = 0) -> dict[str, Any]:
    """Out-of-fold predictions, folds grouped by case (a case's runs are never split), then the
    calibration error and the accuracy of each level. A level with fewer than `min_level_n` records
    reports its count and no accuracy."""
    folds = folds or int(_limits()["folds"])
    cases = sorted({str(r["case_id"]) for r in records})
    fold_of = {c: i % folds for i, c in enumerate(cases)}
    probs: list[float] = [0.0] * len(records)
    for k in range(folds):
        train = [r for r in records if fold_of[str(r["case_id"])] != k]
        test = [i for i, r in enumerate(records) if fold_of[str(r["case_id"])] == k]
        if not test:
            continue
        cal = Calibrator.fit(train) if train else Calibrator.prior(0.5)
        for i in test:
            probs[i] = cal.predict(Signals(**records[i]["signals"]))
    outcomes = [bool(r["pass"]) for r in records]
    minimum = min_level_n()
    by_level: dict[str, list[bool]] = {name: [] for name in LEVELS}
    for p, y in zip(probs, outcomes, strict=True):
        by_level[level(p)].append(y)
    accuracy = {
        name: (sum(ys) / len(ys) if len(ys) >= minimum else None) for name, ys in by_level.items()
    }
    return {
        "n": len(records),
        "calibration_error": calibration_error(probs, outcomes),
        "accuracy_by_level": accuracy,
        "n_by_level": {name: len(ys) for name, ys in by_level.items()},
        "thin_levels": [name for name, ys in by_level.items() if len(ys) < minimum],
        "min_level_n": minimum,
        "folds": folds,
        "base_rate": (sum(outcomes) / len(outcomes)) if outcomes else None,
        "cut_points": cut_points(),
    }


# -- reading conversations ------------------------------------------------------------------------

_BENCH_HIT = re.compile(r"ID:\s*(\S+)\s*\n\s*Score:\s*(-?[0-9.]+)")
_MARKER = re.compile(r"\[doc:([^\]\s]+)\]")


def parse_hits(text: str) -> list[SearchHit]:
    """Hits from a policy search result: the bank server's JSON list, or the benchmark's text."""
    text = text or ""
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        data = None
    if isinstance(data, list) and data and all(isinstance(d, dict) for d in data):
        out = []
        for d in data:
            doc = d.get("doc_id") or d.get("id")
            if doc is not None and isinstance(d.get("score"), int | float):
                out.append(SearchHit(str(doc), float(d["score"])))
        return out
    return [SearchHit(m.group(1), float(m.group(2))) for m in _BENCH_HIT.finditer(text)]


def parse_citations(text: str) -> list[Citation]:
    return [Citation(doc_id=m.group(1)) for m in _MARKER.finditer(text or "")]


def _contents(messages: Iterable[dict[str, Any]], role: str) -> list[str]:
    return [str(m.get("content") or "") for m in messages if m.get("role") == role]


def conversation_signals(
    messages: Sequence[dict[str, Any]],
    reply_text: str,
    verdict: Verdict | dict[str, Any] | None = None,
    citations: Sequence[Citation] | None = None,
) -> Signals:
    searches = [h for h in (parse_hits(c) for c in _contents(messages, "tool")) if h]
    latest = searches[-1] if searches else []
    retrieved = {h.doc_id for hits in searches for h in hits}
    if isinstance(verdict, dict):
        verdict = Verdict(**verdict)
    cites = list(citations) if citations is not None else parse_citations(reply_text)
    return signals(verdict, latest, cites, retrieved=retrieved)


def score_state(state: dict[str, Any], calibrator: Calibrator) -> dict[str, str]:
    """The confidence a reply shows: level and reason, from the core's state for that thread."""
    move = state.get("move") or {}
    text = str(move.get("text") or "")
    raw_cites = state.get("citations")
    cites = [Citation(**c) if isinstance(c, dict) else c for c in raw_cites] if raw_cites else None
    s = conversation_signals(state.get("log") or [], text, state.get("verdict"), cites)
    return {"level": level(calibrator.predict(s)), "reason": reason(s)}


def load_default() -> Calibrator | None:
    return Calibrator.load(MODEL_FILE) if MODEL_FILE.is_file() else None


# -- fitting on run records -----------------------------------------------------------------------


def records_from_runs(run_dir: Path) -> list[dict[str, Any]]:
    """One record per live run: its case, its signals at the final reply, and whether it passed."""
    out = []
    lines = (run_dir / "runs.jsonl").read_text(encoding="utf-8").splitlines()
    for line in lines:
        if not line.strip():
            continue
        run = json.loads(line)
        if run.get("model_mode") != "live":
            continue
        path = run_dir / "transcripts" / f"{run['case_id']}-{run['run']}.json"
        if not path.is_file():
            continue
        messages = json.loads(path.read_text(encoding="utf-8")).get("messages", [])
        said = [c for c in _contents(messages, "assistant") if c.strip()]
        s = conversation_signals(messages, said[-1] if said else "", run.get("verdict"))
        out.append(
            {"case_id": run["case_id"], "signals": s.model_dump(), "pass": bool(run["pass"])}
        )
    return out


def _commit() -> str:
    """The commit the fit ran at: TELLER_COMMIT from make (git can't see a worktree's repository
    from inside the dev container), else git."""
    if os.environ.get("TELLER_COMMIT"):
        return os.environ["TELLER_COMMIT"]
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True, cwd=ROOT
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m teller.confidence")
    sub = ap.add_subparsers(dest="cmd", required=True)
    fit = sub.add_parser("fit", help="fit on live dev run records and write the calibration")
    fit.add_argument("--runs", action="append", required=True, help="a results/<exp>/<arm> folder")
    args = ap.parse_args(argv)
    records: list[dict[str, Any]] = []
    for d in args.runs:
        records.extend(records_from_runs(ROOT / d))
    if not records:
        print("confidence: no live run records with transcripts found", file=sys.stderr)
        return 1
    report = calibrate(records)
    model = Calibrator.fit(records)
    model.save(MODEL_FILE)
    report.update(
        {
            "source_runs": sorted(args.runs),
            "commit": _commit(),
            "model_mode": "live",
            "signals_present": {
                name: sum(1 for r in records if r["signals"][name] is not None) for name in SIGNALS
            },
            "features_used": model.features,
            "outcome": "the run passed (runs.jsonl `pass`)",
        }
    )
    CALIBRATION_FILE.parent.mkdir(parents=True, exist_ok=True)
    CALIBRATION_FILE.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n", "utf-8")
    print(
        f"confidence: n={report['n']} calibration_error={report['calibration_error']:.3f} "
        f"n_by_level={report['n_by_level']} accuracy_by_level={report['accuracy_by_level']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
