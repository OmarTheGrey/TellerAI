"""The retrieval experiment: arithmetic and result files (WP 4.2, 4.3; contracts section 10)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from evals.retrieval import run

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "results" / "retrieval"
FIELDS = ("recall_at_1", "recall_at_5", "recall_at_10", "mrr", "latency_p95_ms", "cost_per_1000")


def test_per_query_metrics() -> None:
    assert run.per_query(["a", "b", "c"], ["b"]) == {"hit_1": 0.0, "hit_5": 1.0, "hit_10": 1.0,
                                                    "rr": 0.5}  # fmt: skip
    assert run.per_query(["x"] * 10, ["b"])["rr"] == 0.0
    # Near-duplicate key documents: the first one found counts.
    assert run.per_query(["z", "d2", "d1"], ["d1", "d2"])["rr"] == 0.5


def test_interval_is_seeded_and_brackets_the_mean() -> None:
    v = [1.0] * 30 + [0.0] * 5
    lo, hi = run.interval(v)
    assert lo <= sum(v) / len(v) <= hi
    assert (lo, hi) == run.interval(v)
    assert run.interval([1.0] * 10) == (1.0, 1.0)


def test_choice_takes_the_cheapest_within_the_best_interval() -> None:
    def s(r5: float, lo: float, hi: float, cpu: float) -> dict[str, dict[str, float]]:
        m = {"value": 0.0, "low": 0.0, "high": 0.0}
        c = {"value": cpu, "low": cpu, "high": cpu}
        return {"recall_at_5": {"value": r5, "low": lo, "high": hi}, "mrr": m,
                "cost_per_1000": m, "compute_seconds_per_1000": c}  # fmt: skip

    summaries = {
        "bm25": s(0.60, 0.43, 0.77, 1.0),
        "dense": s(0.85, 0.74, 0.97, 8.0),  # just below the best interval
        "hybrid": s(0.91, 0.80, 1.0, 9.0),
        "hybrid_rerank": s(0.94, 0.86, 1.0, 400.0),
    }
    c = run.choose(summaries)
    assert c["best"] == "hybrid_rerank" and c["within"] == ["hybrid", "hybrid_rerank"]
    assert c["choice"] == "hybrid"


@pytest.mark.skipif(not (RESULTS / "choice.json").exists(), reason="make retrieval-eval not run")
def test_result_files_have_the_contract_shape() -> None:
    for name in ("bm25", "dense", "hybrid", "hybrid_rerank"):
        body = json.loads((RESULTS / f"{name}.json").read_text(encoding="utf-8"))
        assert body["n_queries"] == 35
        for f in FIELDS:
            m = body[f]
            assert m["low"] <= m["value"] <= m["high"], (name, f)
        assert len(body["queries"]) == 35 and body["split"] == "test"
        assert body["arabic_or_mixed"]["n_queries"] >= 8
    choice = json.loads((RESULTS / "choice.json").read_text(encoding="utf-8"))
    assert choice["choice"] in choice["within"]


def test_equal_cost_tie_goes_to_less_work_not_to_timing_noise() -> None:
    """Both cost $0; hybrid happened to time a little faster, but does dense's work plus BM25."""
    m = {"value": 0.0, "low": 0.0, "high": 0.0}

    def s(r5: float, wall: float) -> dict[str, dict[str, float]]:
        return {"recall_at_5": {"value": r5, "low": r5 - 0.1, "high": min(1.0, r5 + 0.1)},
                "mrr": m, "cost_per_1000": m,
                "compute_seconds_per_1000": {"value": wall, "low": wall, "high": wall}}  # fmt: skip

    c = run.choose({"dense": s(0.91, 50.2), "hybrid": s(0.83, 49.1),
                    "hybrid_rerank": s(0.91, 1934.0)})  # fmt: skip
    assert c["within"] == ["dense", "hybrid", "hybrid_rerank"] and c["choice"] == "dense"


def test_probe_needs_a_query(capsys: Any) -> None:
    """make retrieval-probe records one query's model calls for the four retrievers."""
    from evals.retrieval import run

    assert run.main(["probe", "live"]) == 2
    assert "probe live|replay QUERY" in capsys.readouterr().out


def test_probe_replay_runs_every_retriever(monkeypatch: Any) -> None:
    from contextlib import contextmanager

    from evals.retrieval import run

    seen: list[str] = []

    class R:
        def __init__(self, n: str) -> None:
            self.n = n

        def search(self, q: str, k: int) -> list[Any]:
            seen.append(self.n)
            return []

    @contextmanager
    def access(mode: str, units: int, needed: bool = True) -> Any:
        yield None

    monkeypatch.setattr(run, "model_access", access)
    monkeypatch.setattr(run, "_retriever", lambda name, settings: R(name))
    assert run.main(["probe", "replay", "annual fee?"]) == 0
    assert sorted(seen) == sorted(run.NAMES)
