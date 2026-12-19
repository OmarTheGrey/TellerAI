"""Confidence (HANDOFF "Confidence"; plan 10 Task 3): computed from the verifier's score, retrieval
strength and citation coverage, calibrated on dev run records, shown as High, Medium or Low with a
short reason. Never the model's own claimed percentage."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

import pytest

from teller import confidence as conf
from teller.core.types import Citation, Verdict

ROOT = Path(__file__).resolve().parents[1]
CALIBRATION = ROOT / "results" / "confidence" / "calibration.json"


@dataclass
class FakeHit:
    doc_id: str
    score: float
    passage: str = ""
    span: str = ""
    reviewed: bool = True


def test_signals_from_verdict_hits_and_citations() -> None:
    s = conf.signals(
        Verdict(outcome="accept", score=0.9),
        [FakeHit("doc_a", 20.0), FakeHit("doc_b", 5.0)],
        [Citation(doc_id="doc_a"), Citation(doc_id="doc_zzz")],
    )
    assert s.verifier_score == pytest.approx(0.9)
    assert 0.0 < s.retrieval_strength < 1.0  # type: ignore[operator]
    assert s.citation_coverage == pytest.approx(0.5)  # one of two cited documents was retrieved


def test_no_evidence_means_unknown_not_zero() -> None:
    s = conf.signals(None, [], [])
    assert s.verifier_score is None and s.retrieval_strength is None
    assert s.citation_coverage is None


def test_hits_retrieved_but_nothing_cited_is_zero_coverage() -> None:
    assert conf.signals(None, [FakeHit("doc_a", 9.0)], []).citation_coverage == 0.0


def test_never_uses_model_percentage() -> None:
    """The verifier's score is an input; anything the answering model says about its own certainty
    is not. A percentage in the reply, in the verifier's reasons or in a citation's claim changes
    neither the signals nor the level, and no output carries a percentage."""
    hits = [FakeHit("doc_a", 12.0)]
    plain = conf.signals(Verdict(outcome="accept", score=0.4), hits, [Citation(doc_id="doc_a")])
    boasting = conf.signals(
        Verdict(outcome="accept", score=0.4, reasons=["I am 99% confident this is right"]),
        hits,
        [Citation(doc_id="doc_a", claim="This is correct (confidence: 98%)")],
    )
    assert plain == boasting
    state = {
        "move": {"text": "I'm 100% sure. Confidence: 97%"},
        "log": [{"role": "assistant", "content": "Confidence 95%"}],
    }
    out = conf.score_state(state, conf.Calibrator.prior(0.3))
    assert set(out) == {"level", "reason"}
    assert "%" not in json.dumps(out)
    assert set(conf.Signals.model_fields) == {
        "verifier_score",
        "retrieval_strength",
        "citation_coverage",
    }


def test_calibration_error_hand_worked() -> None:
    # Ten bins of width 0.1. Bin [0.1, 0.2): p = 0.1, 0.1, outcomes 0, 1 -> |0.1 - 0.5| = 0.4.
    # Bin [0.9, 1.0]: p = 0.9, 0.9, outcomes 1, 1 -> |0.9 - 1.0| = 0.1. Error = 2/4*0.4 + 2/4*0.1.
    err = conf.calibration_error([0.1, 0.1, 0.9, 0.9], [False, True, True, True])
    assert err == pytest.approx(0.25)
    assert conf.calibration_error([1.0], [True]) == pytest.approx(0.0)  # 1.0 falls in the top bin


def test_level_cut_points_come_from_limits() -> None:
    cuts = conf.cut_points()
    assert cuts["high"] > cuts["medium"]
    assert conf.level(cuts["high"]) == "High"
    assert conf.level(cuts["medium"]) == "Medium"
    assert conf.level(cuts["medium"] - 0.01) == "Low"


def _records(n_cases: int, strong_pass: float, weak_pass: float) -> list[dict]:
    """Synthetic records: strong retrieval passes more often than weak retrieval."""
    out = []
    for i in range(n_cases):
        strong = i % 2 == 0
        rate = strong_pass if strong else weak_pass
        for run in range(5):
            out.append(
                {
                    "case_id": f"case{i}",
                    "signals": {
                        "verifier_score": None,
                        "retrieval_strength": 0.9 if strong else 0.2,
                        "citation_coverage": None,
                    },
                    "pass": run < round(rate * 5),
                }
            )
    return out


def test_calibrator_learns_that_strong_retrieval_passes_more() -> None:
    cal = conf.Calibrator.fit(_records(20, 1.0, 0.2))
    strong = cal.predict(conf.Signals(retrieval_strength=0.9))
    weak = cal.predict(conf.Signals(retrieval_strength=0.2))
    assert strong > 0.75 > 0.5 > weak
    assert cal.features == ["retrieval_strength"]  # constant or missing signals are dropped
    # A signal missing at prediction time takes its training mean instead of failing.
    assert 0.0 < cal.predict(conf.Signals()) < 1.0


def test_calibrator_round_trips_through_json(tmp_path: Path) -> None:
    cal = conf.Calibrator.fit(_records(10, 0.8, 0.2))
    path = tmp_path / "model.json"
    cal.save(path)
    again = conf.Calibrator.load(path)
    s = conf.Signals(retrieval_strength=0.7)
    assert again.predict(s) == pytest.approx(cal.predict(s))


def test_thin_level_reported_with_count() -> None:
    """A level with too few records gets its count and no accuracy, instead of a number from a
    handful of runs."""
    report = conf.calibrate(_records(4, 1.0, 0.0), folds=2)
    minimum = conf.min_level_n()
    for name in ("High", "Medium", "Low"):
        n = report["n_by_level"][name]
        if n < minimum:
            assert report["accuracy_by_level"][name] is None
            assert name in report["thin_levels"]
    assert report["n"] == 20
    assert sum(report["n_by_level"].values()) == 20


def test_reason_is_short_and_plain() -> None:
    cases = [
        conf.Signals(),
        conf.Signals(verifier_score=0.1, retrieval_strength=0.9, citation_coverage=1.0),
        conf.Signals(verifier_score=0.9, retrieval_strength=0.1, citation_coverage=1.0),
        conf.Signals(verifier_score=0.9, retrieval_strength=0.9, citation_coverage=0.0),
        conf.Signals(verifier_score=0.9, retrieval_strength=0.9, citation_coverage=0.5),
        conf.Signals(verifier_score=0.9, retrieval_strength=0.9, citation_coverage=1.0),
    ]
    reasons = {conf.reason(s) for s in cases}
    assert len(reasons) == len(cases)  # each situation reads differently
    for r in reasons:
        assert len(r.split()) <= 8, r
        assert not re.search(r"\d|%|score|bm25|retriev|verifier|signal", r, re.I), r
        assert r[0].isupper() and not r.endswith(".")


def test_hits_parsed_from_benchmark_and_bank_search_results() -> None:
    bench = (
        "1. Fees\n   ID: doc_fees_001\n   Score: 18.7190\n   Content: ...\n"
        "2. X\n   ID: doc_x\n   Score: 3.5"
    )
    bank = json.dumps([{"id": "doc_y", "title": "Y", "score": 7.25, "content": "..."}])
    assert [(h.doc_id, h.score) for h in conf.parse_hits(bench)] == [
        ("doc_fees_001", 18.719),
        ("doc_x", 3.5),
    ]
    assert [(h.doc_id, h.score) for h in conf.parse_hits(bank)] == [("doc_y", 7.25)]
    assert conf.parse_hits("not a search result") == []


def test_citation_markers_read_from_reply_text() -> None:
    cites = conf.parse_citations("Fees are waived [doc:doc_fees_001], see also [doc:doc_x].")
    assert [c.doc_id for c in cites] == ["doc_fees_001", "doc_x"]


def test_score_state_reads_the_conversation() -> None:
    search = json.dumps([{"id": "doc_y", "title": "Y", "score": 90.0, "content": "..."}])
    state = {
        "log": [
            {"role": "user", "content": "what is the fee?"},
            {"role": "tool", "tool_call_id": "1", "content": search},
        ],
        "move": {"text": "It is waived [doc:doc_y]."},
    }
    cal = conf.Calibrator.fit(_records(20, 1.0, 0.2))
    out = conf.score_state(state, cal)
    assert out["level"] == "High"


@pytest.mark.skipif(not CALIBRATION.is_file(), reason="calibration not computed yet")
def test_calibration_file_shape() -> None:
    data = json.loads(CALIBRATION.read_text(encoding="utf-8"))
    for key in ("n", "calibration_error", "accuracy_by_level", "n_by_level", "source_runs"):
        assert key in data
    assert set(data["accuracy_by_level"]) == {"High", "Medium", "Low"}
    assert data["n"] == sum(data["n_by_level"].values())


@pytest.mark.skipif(not CALIBRATION.is_file(), reason="calibration not computed yet")
def test_high_more_accurate_than_medium_on_dev() -> None:
    """HANDOFF "Confidence": High must be right more often than Medium on the dev records. A thin
    level has no accuracy to compare: the file must say so (thin_levels, counts), and the test is
    skipped with the counts, never passed (decision 171; build/parallel/M9-report.md)."""
    data = json.loads(CALIBRATION.read_text(encoding="utf-8"))
    acc = data["accuracy_by_level"]
    thin = [name for name in ("High", "Medium") if acc[name] is None]
    for name in thin:
        assert name in data["thin_levels"]
        assert data["n_by_level"][name] < data["min_level_n"]
    if thin:
        pytest.skip(
            f"NOT SHOWN: {', '.join(thin)} too thin to compare on {data['source_runs']}: "
            f"n_by_level={data['n_by_level']}, minimum {data['min_level_n']}"
        )
    assert acc["High"] > acc["Medium"]
