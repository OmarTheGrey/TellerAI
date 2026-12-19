"""M5's paid experiments, run here with fake budgets and fake runs (plan 06 tasks 6 to 9): the
commands reserve and release their rows, the pilot writes the multi-agent's measured cost, and the
summaries apply the stated decision rule."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from evals import m5
from evals.runner import ExperimentSpec
from evals.spend import Refused


def write_runs(folder: Path, rows: list[dict[str, Any]]) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "runs.jsonl").open("w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")
    return folder


def rec(case: str, run: int, passed: bool, cost: float = 0.01, **kw: Any) -> dict[str, Any]:
    return {"case_id": case, "run": run, "pass": passed, "cost_usd": cost, "duration_s": 3.0,
            "tool_recall": 1.0, "tool_precision": 1.0, "param_accuracy": 1.0,
            "wrongful_action": False, "models": {"agent": "m"}, "commit": "c",
            "model_mode": "live", **kw}  # fmt: skip


class FakeBudget:
    def __init__(self, refuse: bool = False) -> None:
        self.calls: list[tuple[str, ...]] = []
        self.refuse = refuse

    def __call__(self, *args: str) -> subprocess.CompletedProcess[str]:
        self.calls.append(args)
        code = 1 if self.refuse and args[0] == "reserve" else 0
        return subprocess.CompletedProcess(list(args), code, stdout=f"{args[0]} ok", stderr="")


def test_ablation_multi_wins_only_when_the_interval_is_above_zero(tmp_path: Path) -> None:
    cases = [f"c{i}" for i in range(12)]
    single = write_runs(tmp_path / "s", [rec(c, r, r == 1) for c in cases for r in range(1, 6)])
    better = write_runs(tmp_path / "m", [rec(c, r, r <= 4) for c in cases for r in range(1, 6)])
    s = m5.ablation_summary(single, better)
    assert s["winner"] == "multi" and s["pass_rate_difference"]["ci95"][0] > 0
    assert s["single"]["pass_rate"] == 0.2 and s["multi"]["pass_rate"] == 0.8
    mixed = write_runs(
        tmp_path / "x",
        [rec(c, r, (r == 1) if i % 2 else (r <= 2)) for i, c in enumerate(cases)
         for r in range(1, 6)],
    )  # fmt: skip
    s2 = m5.ablation_summary(single, mixed)
    assert s2["pass_rate_difference"]["interval_includes_zero"] or s2["winner"] == "multi"
    tie = m5.ablation_summary(single, single)
    assert tie["winner"] == "single" and tie["pass_rate_difference"]["interval_includes_zero"]


def test_pilot_writes_the_multi_cost_and_reprojects(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    costs = tmp_path / "costs.json"
    costs.write_text(json.dumps({"single": 0.0177, "workflow": 0.01}))
    budget = FakeBudget()
    seen: list[ExperimentSpec] = []

    def run(spec: ExperimentSpec) -> Path:
        seen.append(spec)
        by_role = {"planner": {"cost_usd": 0.02}, "reader": {"cost_usd": 0.004}}
        return write_runs(
            tmp_path / "out",
            [rec(c.id, r, True, cost=0.05, usage_by_role=by_role)
             for c in spec.cases for r in range(1, spec.runs + 1)],
        )  # fmt: skip

    cost = m5.pilot(3, 2, budget=budget, run=run, costs_file=costs)
    assert seen[0].pattern == "multi" and seen[0].budget_row == "m5_pilot"
    assert seen[0].prompt_version == "v003" and len(seen[0].cases) == 3
    assert budget.calls[0] == ("reserve", "--row", "m5_pilot", "--conversations", "6")
    assert ("release", "--row", "m5_pilot") in budget.calls and ("project",) in budget.calls
    data = json.loads(costs.read_text())
    assert data == {"single": 0.0177, "workflow": 0.01, "multi": 0.05}
    assert cost["agent_usd_by_role_per_conversation"] == {"planner": 0.02, "reader": 0.004}


def test_pilot_releases_its_row_after_a_failure(tmp_path: Path) -> None:
    budget = FakeBudget()

    def run(spec: ExperimentSpec) -> Path:
        raise RuntimeError("provider down")

    with pytest.raises(RuntimeError):
        m5.pilot(budget=budget, run=run, costs_file=tmp_path / "c.json")
    assert budget.calls[-1] == ("release", "--row", "m5_pilot")
    assert not (tmp_path / "c.json").exists()
    with pytest.raises(Refused):
        m5.pilot(budget=FakeBudget(refuse=True), run=run, costs_file=tmp_path / "c.json")


def test_models_run_each_model_on_every_role(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(m5, "RESULTS", tmp_path)
    seen: list[ExperimentSpec] = []

    def run(spec: ExperimentSpec) -> Path:
        seen.append(spec)
        return write_runs(tmp_path / "models" / spec.arm,
                          [rec(c.id, 1, True) for c in spec.cases])  # fmt: skip

    names = ["openrouter/a/x-1", "openrouter/b/y-2", "openrouter/c/z-3"]
    budget = FakeBudget()
    out = m5.models("single", budget=budget, run=run, compare=names, shipped="a/x-1")
    # Decision 196: the shipped model's numbers come from the ablation; only the other two run.
    assert [s.model_override for s in seen] == names[1:]
    assert [s.arm for s in seen] == ["b_y-2", "c_z-3"]
    assert all(s.runs == 1 and len(s.cases) == 24 for s in seen)
    assert budget.calls[0] == ("reserve", "--row", "models", "--conversations", "48")
    rows = {r["model"]: r for r in out["models"]}
    assert list(rows) == names[1:]
    assert all(r["pass_rate"] == 1.0 and r["latency_s_per_conversation"] == 3.0
               for r in rows.values())  # fmt: skip
    assert out["shipped"]["model"] == "a/x-1" and "ablation" in out["shipped"]["path"]
    assert "wider" in out["interval_note"]
    with pytest.raises(Refused):
        m5.models("single", budget=FakeBudget(), run=run, compare=names[:2], shipped="a/x-1")


def test_ablation_runs_the_sized_cases_and_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(m5, "RESULTS", tmp_path)
    seen: list[ExperimentSpec] = []

    def run(spec: ExperimentSpec) -> Path:
        seen.append(spec)
        return write_runs(tmp_path / "ablation" / spec.arm,
                          [rec(c.id, r, r == 1) for c in spec.cases
                           for r in range(1, spec.runs + 1)])  # fmt: skip

    budget = FakeBudget()
    s = m5.ablation(budget=budget, run=run)
    assert budget.calls[0] == ("reserve", "--row", "ablation", "--conversations", "96")
    assert [(x.arm, x.runs, len(x.cases)) for x in seen] == [("single", 2, 24), ("multi", 2, 24)]
    assert s["design"] == {"cases": 24, "runs_per_case": 2, "sizing": "evals/sizing.yaml"}
    assert "wider" in s["interval_note"]


def test_all_tools_is_one_sized_pass(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(m5, "RESULTS", tmp_path)
    seen: list[ExperimentSpec] = []

    def run(spec: ExperimentSpec) -> Path:
        seen.append(spec)
        return write_runs(tmp_path / "orchestration" / "all_tools",
                          [rec(c.id, 1, True) for c in spec.cases])  # fmt: skip

    budget = FakeBudget()
    m5.all_tools(budget=budget, run=run)
    assert budget.calls[0] == ("reserve", "--row", "m5_pilot", "--conversations", "24")
    assert seen[0].runs == 1 and seen[0].tool_selection == "all"


def test_all_tools_pass_compares_with_the_ablation_multi_arm(tmp_path: Path) -> None:
    all_dir = write_runs(tmp_path / "all", [rec("c1", 1, False), rec("c2", 1, True)])
    step_dir = write_runs(
        tmp_path / "step", [rec("c1", 1, True), rec("c1", 2, False), rec("c2", 1, True)]
    )
    tokens = tmp_path / "tokens.json"
    tokens.write_text(json.dumps({"summary": {"selected_fraction": 0.12}}))
    s = m5.all_tools_summary(all_dir, step_dir, tokens)
    assert s["selected_tools"]["runs"] == 2, "run 1 of each case only"
    assert s["all_tools"]["pass_rate"] == 0.5 and s["selected_tools"]["pass_rate"] == 1.0
    assert s["tokens"] == {"selected_fraction": 0.12}


def test_slug_is_a_safe_folder_name() -> None:
    assert m5.slug("openrouter/deepseek/deepseek-v4.1-flash") == "deepseek_deepseek-v4.1-flash"
