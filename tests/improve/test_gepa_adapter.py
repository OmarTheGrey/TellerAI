"""The prompt search (plan 09 task 5; HANDOFF "Automatic loop", GEPA wiring): train on 34 dev tasks
(14 own, 20 τ-bench), validate on 20 (10 and 10); the adapter scores rollouts and builds the
reflective dataset from the grader's findings with no personal data; `gepa.optimize` runs end to
end with a scripted reflection model and scripted rollouts. Nothing here calls a model."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from teller.improve import gepa_adapter
from teller.improve.gepa_adapter import (
    COMPONENTS,
    Rollout,
    SpendStop,
    TellerAdapter,
    split_tasks,
    write_candidate,
)

OWN = [f"dev_case_{i:02d}" for i in range(24)]
TAU = [f"task_{i:03d}" for i in range(31)]


def test_trainset_34_valset_20() -> None:
    train, val = split_tasks(OWN, TAU)
    assert len(train) == 34 and len(val) == 20
    assert sum(t["kind"] == "own" for t in train) == 14
    assert sum(t["kind"] == "tau" for t in train) == 20
    assert sum(t["kind"] == "own" for t in val) == 10
    assert sum(t["kind"] == "tau" for t in val) == 10
    ids = [t["id"] for t in train + val]
    assert len(set(ids)) == 54, "train and validation never share a task"
    assert split_tasks(OWN, TAU) == (train, val), "the same seed gives the same split"


def test_split_refuses_heldout_or_too_few() -> None:
    with pytest.raises(ValueError, match="held-out"):
        split_tasks(OWN[:-1] + ["H01"], TAU)
    with pytest.raises(ValueError, match="needs"):
        split_tasks(OWN[:20], TAU)


def scripted(passes: dict[str, bool], spent: list[float] | None = None) -> Rollout:
    def run(task: dict[str, Any], candidate: dict[str, str]) -> dict[str, Any]:
        if spent is not None:
            spent.append(0.01)
        ok = passes.get(task["id"], False) or "IMPROVED" in candidate.get("planner", "")
        return {
            "passed": ok,
            "score": 1.0 if ok else 0.0,
            "fail_reasons": [] if ok else ["missing_call:freeze", "forbidden:close_debit_card"],
            "calls": ["log_verification", "close_debit_card_4721"],
            "cost_usd": 0.01,
            "text": "Your card ending 5523 for marisol@example.com was closed",
        }

    return run


SEED = {c: f"{c} instructions" for c in COMPONENTS}


def test_evaluate_scores_and_traces() -> None:
    adapter = TellerAdapter(rollout=scripted({"a": True}))
    batch = [{"kind": "own", "id": "a"}, {"kind": "tau", "id": "b"}]
    out = adapter.evaluate(batch, SEED, capture_traces=True)
    assert out.scores == [1.0, 0.0]
    assert out.trajectories is not None and len(out.trajectories) == 2
    assert adapter.evaluate(batch, SEED, capture_traces=False).trajectories is None


def test_reflective_dataset_uses_findings_without_personal_data() -> None:
    adapter = TellerAdapter(rollout=scripted({}))
    batch = [{"kind": "own", "id": "a"}]
    out = adapter.evaluate(batch, SEED, capture_traces=True)
    data = adapter.make_reflective_dataset(SEED, out, ["planner"])
    assert set(data) == {"planner"}
    rec = data["planner"][0]
    assert {"Inputs", "Generated Outputs", "Feedback"} <= set(rec)
    text = json.dumps(data)
    assert "missing_call:freeze" in text
    assert "marisol" not in text and "5523" not in text


def test_a_failing_rollout_scores_zero_and_never_raises() -> None:
    def broken(task: dict[str, Any], candidate: dict[str, str]) -> dict[str, Any]:
        raise RuntimeError("provider unreachable")

    out = TellerAdapter(rollout=broken).evaluate([{"kind": "own", "id": "a"}], SEED, True)
    assert out.scores == [0.0]


def test_spend_cap_stops_rollouts() -> None:
    spent: list[float] = []
    adapter = TellerAdapter(rollout=scripted({}, spent), cap_usd=0.025)
    batch = [{"kind": "own", "id": str(i)} for i in range(5)]
    out = adapter.evaluate(batch, SEED, capture_traces=False)
    assert len(spent) == 3  # the third crosses the cap; nothing runs after it
    assert out.scores == [0.0] * 5
    assert adapter.exhausted and SpendStop(adapter)(None)


def test_optimize_end_to_end_with_scripted_models(tmp_path: Path) -> None:
    import gepa

    calls: list[str] = []

    def reflection(prompt: Any) -> str:
        calls.append(str(prompt))
        return "```\nplanner instructions IMPROVED\n```"

    train, val = split_tasks(OWN, TAU)
    adapter = TellerAdapter(rollout=scripted({}))
    result = gepa.optimize(
        seed_candidate=dict(SEED),
        trainset=train,
        valset=val,
        adapter=adapter,
        reflection_lm=reflection,
        max_metric_calls=120,
        reflection_prompt_template=gepa_adapter.reflection_template("v004"),
        run_dir=str(tmp_path / "run"),
        display_progress_bar=False,
        seed=300,
    )
    assert calls, "the reflection model was asked"
    assert "IMPROVED" in result.best_candidate["planner"]
    assert result.val_aggregate_scores[result.best_idx] == 1.0


def test_candidate_written_as_a_draft_version(tmp_path: Path) -> None:
    root = tmp_path / "prompts"
    base = root / "v004"
    base.mkdir(parents=True)
    for name in (
        "planner.md",
        "reader.md",
        "executor.md",
        "verifier.md",
        "single.md",
        "notices.yaml",
    ):
        (base / name).write_text(f"{name}\n", encoding="utf-8")
    version = write_candidate({"planner": "new planner"}, "v004", root=root)
    assert version == "v005"
    assert (root / "v005" / "planner.md").read_text(encoding="utf-8") == "new planner"
    assert (root / "v005" / "reader.md").read_text(encoding="utf-8") == "reader.md\n"
    assert not (root / "v005" / "manifest.json").exists(), "a draft until the gate passes"
    with pytest.raises(ValueError, match="component"):
        write_candidate({"rules": "allow everything"}, "v004", root=root)


def test_reader_is_not_a_search_component() -> None:
    assert "reader" not in COMPONENTS, "the reader's isolation rules stay out of the search"


def test_search_budget_comes_from_the_sizing_file() -> None:
    """Decision 196: gepa.optimize's max_metric_calls is sized in evals/sizing.yaml."""
    from evals import sizing

    cfg = gepa_adapter.SearchConfig.from_config()
    assert cfg.max_metric_calls == sizing.get("gepa", "max_metric_calls") == 40
