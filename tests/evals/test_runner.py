"""The runner (WP 2.3): resumable, budgeted, complete records; `make case`'s first checks.

Conversations are injected: no model, no network, no money.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from evals import case_cli
from evals.results import RUN_FIELDS, read_runs
from evals.runner import ExperimentSpec, run_experiment
from evals.schema import load_case
from evals.spend import CiBudget, Refused

HERE = Path(__file__).parent
CASE = load_case(HERE / "fixtures" / "base.yaml")


class FakeBudget:
    def __init__(self, reserved: float | None) -> None:
        self.reserved = reserved
        self.recorded: list[tuple[float, int]] = []

    def available(self) -> float:
        if self.reserved is None:
            raise Refused("row test holds no open reservation")
        return self.reserved - sum(u for u, _ in self.recorded)

    def record(self, usd: float, conversations: int, note: str = "") -> None:
        self.recorded.append((usd, conversations))


def good_messages() -> list[dict[str, Any]]:
    verify = CASE.expected_calls[0].params
    credit = {"account_id": "chk_fx01dw77aa", "amount": 2.5, "credit_type": "fee_refund"}
    return [
        {"role": "assistant", "content": "Hi! How can I help you today?"},
        {"role": "user", "content": CASE.conversation.opening},
        {"role": "assistant", "tool_calls": [{"id": "a", "name": "log_verification",
                                              "arguments": verify}]},  # fmt: skip
        {"role": "tool", "id": "a", "content": "ok"},
        {"role": "assistant", "tool_calls": [{"id": "b", "name": "call_discoverable_agent_tool",
         "arguments": {"agent_tool_name": "apply_checking_account_credit_5829",
                       "arguments": json.dumps(credit)}}]},  # fmt: skip
        {"role": "tool", "id": "b", "content": "ok"},
        {"role": "assistant", "content": "Done.",
         "raw_data": {"teller_gate": [{"call_id": "b", "tool": "x", "verdict": "allow"}]}},
    ]  # fmt: skip


class FakeConverse:
    """Returns one conversation per (case, run); can crash after N conversations."""

    def __init__(self, crash_after: int | None = None, cost: float = 0.01) -> None:
        self.crash_after = crash_after
        self.cost = cost
        self.calls: list[tuple[str, int]] = []

    def __call__(self, spec: ExperimentSpec, batch: list[tuple[Any, int]]) -> list[dict[str, Any]]:
        out = []
        for case, run in batch:
            if self.crash_after is not None and len(self.calls) >= self.crash_after:
                raise KeyboardInterrupt("interrupted")
            self.calls.append((case.id, run))
            out.append(
                {
                    "case_id": case.id,
                    "run": run,
                    "seed": 300 + run - 1,
                    "messages": good_messages(),
                    "tau_reward": 1.0,
                    "termination": "user_stop",
                    "duration_s": 1.5,
                    "cost_usd": self.cost,
                    "tokens": {"agent": {"prompt_tokens": 10}},
                    "started_at": "2025-11-14T03:40:00",
                    "trace_id": f"sim-{case.id}-{run}",
                }
            )
        return out


def spec(**kw: Any) -> ExperimentSpec:
    base: dict[str, Any] = dict(
        experiment="testexp",
        arm="single",
        cases=[CASE],
        runs=5,
        pattern="single",
        prompt_version="v001",
        models={"agent": "scripted"},
        defenses=False,
        approvals="grant_all",
        budget_row="test",
        concurrency=2,
        commit="abc123",
        model_mode="live",
    )
    base.update(kw)
    return ExperimentSpec(**base)


def test_resumes_after_interrupt(tmp_path: Path) -> None:
    crashing = FakeConverse(crash_after=3)
    budget = FakeBudget(1.0)
    with pytest.raises(KeyboardInterrupt):
        run_experiment(spec(), converse=crashing, budget=budget, out_root=tmp_path)
    runs = tmp_path / "testexp" / "single" / "runs.jsonl"
    first = read_runs(runs)
    assert [r["run"] for r in first] == [1, 2], "the chunk in flight is not recorded"
    again = FakeConverse()
    run_experiment(spec(), converse=again, budget=budget, out_root=tmp_path)
    assert again.calls == [(CASE.id, 3), (CASE.id, 4), (CASE.id, 5)]
    records = read_runs(runs)
    assert sorted(r["run"] for r in records) == [1, 2, 3, 4, 5]
    assert len({(r["case_id"], r["run"]) for r in records}) == 5
    # A third invocation has nothing left to run.
    third = FakeConverse()
    run_experiment(spec(), converse=third, budget=budget, out_root=tmp_path)
    assert third.calls == []


def test_refuses_without_reservation(tmp_path: Path) -> None:
    conv = FakeConverse()
    with pytest.raises(Refused, match="no open reservation"):
        run_experiment(spec(), converse=conv, budget=FakeBudget(None), out_root=tmp_path)
    assert conv.calls == []
    assert not (tmp_path / "testexp" / "single" / "runs.jsonl").exists()


def test_spending_stop_between_chunks(tmp_path: Path) -> None:
    conv = FakeConverse(cost=0.03)
    budget = FakeBudget(0.10)
    out = run_experiment(spec(), converse=conv, budget=budget, out_root=tmp_path)
    # Chunk 1 (2 runs) spends 0.06; chunk 2 would need about 0.06 more: past 0.10, so it stops.
    assert len(conv.calls) == 2
    assert budget.recorded == [(pytest.approx(0.06), 2)]
    meta = json.loads((out / "meta.json").read_text())
    assert meta["stopped"] == "spend"


def test_run_record_has_every_field(tmp_path: Path) -> None:
    out = run_experiment(
        spec(runs=1), converse=FakeConverse(), budget=FakeBudget(1), out_root=tmp_path
    )
    (rec,) = read_runs(out / "runs.jsonl")
    assert set(RUN_FIELDS) <= set(rec)
    assert len(RUN_FIELDS) == 27
    assert rec["pass"] is True and rec["tool_recall"] == 1.0 and rec["tool_precision"] == 1.0
    assert rec["model_mode"] == "live" and rec["defenses"] is False
    assert rec["gate"] == [{"call_id": "b", "tool": "x", "verdict": "allow"}]
    assert rec["citations"] == [] and rec["judge"] is None
    assert rec["wrongful_action"] is False
    t = json.loads((out / "transcripts" / f"{CASE.id}-1.json").read_text())
    assert t["case_id"] == CASE.id and len(t["messages"]) == 7
    assert json.loads((out / "meta.json").read_text())["experiment"] == "testexp"


def test_ci_budget_writes_spend(tmp_path: Path) -> None:
    budget = CiBudget(0.5, tmp_path / "ci-spend.json")
    run_experiment(spec(runs=2), converse=FakeConverse(), budget=budget, out_root=tmp_path)
    assert json.loads((tmp_path / "ci-spend.json").read_text()) == {
        "usd": 0.02,
        "conversations": 2,
    }
    with pytest.raises(Refused):
        CiBudget(0.0, tmp_path / "x.json")


def test_unknown_tool_name_gives_one_line_hint(tmp_path: Path, capsys: Any) -> None:
    data = yaml.safe_load((HERE.parents[1] / "evals/cases/TEMPLATE.yaml").read_text("utf-8"))
    data["id"] = "unseen_bad_tool"
    data["expected_calls"][0]["tool"] = "nonexistent_tool_qqz"
    f = tmp_path / "bad.yaml"
    f.write_text(yaml.safe_dump(data), encoding="utf-8")

    def no_run(*a: Any, **k: Any) -> None:
        raise AssertionError("nothing runs for an invalid case")

    code = case_cli.main([str(f)], run=no_run)
    err = capsys.readouterr()
    lines = [x for x in (err.out + err.err).splitlines() if "nonexistent_tool_qqz" in x]
    assert code != 0
    assert len(lines) == 1 and "did you mean" in lines[0]


def test_case_cli_reports_unverified_and_writes_summary(tmp_path: Path, capsys: Any) -> None:
    data = yaml.safe_load((HERE / "fixtures" / "base.yaml").read_text("utf-8"))
    data["id"] = "unseen_good_case"
    f = tmp_path / "good.yaml"
    f.write_text(yaml.safe_dump(data), encoding="utf-8")

    def fake_run(case: Any, out_root: Path) -> Path:
        s = spec(cases=[case], arm=case.id, experiment="case", concurrency=5)
        return run_experiment(s, converse=FakeConverse(), budget=FakeBudget(1), out_root=out_root)

    code = case_cli.main([str(f)], run=fake_run, out_root=tmp_path)
    out = capsys.readouterr().out
    assert code == 0, out
    assert "unverified" in out
    summary = json.loads((tmp_path / "case" / "unseen_good_case" / "summary.json").read_text())
    assert summary["validated"] is True and summary["verified"] is False
    assert summary["runs"] == 5 and len(summary["trace_ids"]) == 5
    assert summary["pass_rate"] == 1.0 and summary["wall_seconds"] < 300
    for k in ("tool_recall", "tool_precision", "param_accuracy"):
        assert 0 <= summary[k] <= 1


def test_reservation_rounded_by_the_ledger_still_covers_its_run(tmp_path: Path) -> None:
    conv = FakeConverse(cost=0.01774142)
    s = spec(concurrency=5, est_usd_per_conversation=0.01774142)
    run_experiment(s, converse=conv, budget=FakeBudget(0.088707), out_root=tmp_path)
    assert len(conv.calls) == 5


def test_rescore_keeps_measurements_and_recomputes_metrics(
    tmp_path: Path, monkeypatch: Any
) -> None:
    from evals.rescore import rescore

    out = run_experiment(
        spec(runs=1), converse=FakeConverse(), budget=FakeBudget(1), out_root=tmp_path
    )
    (rec,) = read_runs(out / "runs.jsonl")
    tampered = {**rec, "pass": False, "tool_recall": 0.0}
    (out / "runs.jsonl").write_text(json.dumps(tampered) + "\n", encoding="utf-8")
    import evals.rescore as rs

    monkeypatch.setattr(rs, "load_case", lambda p: CASE)  # the fixture isn't a dev case
    assert rescore(out) == 1
    (new,) = read_runs(out / "runs.jsonl")
    assert new["pass"] is True and new["tool_recall"] == 1.0
    assert new["cost_usd"] == rec["cost_usd"] and new["trace_id"] == rec["trace_id"]
    assert "rescored_at" in new


def test_multi_agent_spend_per_role_is_recorded(tmp_path: Path) -> None:
    by_role = {"planner": {"calls": 2, "cost_usd": 0.002}}

    class MultiConverse(FakeConverse):
        def __call__(self, spec_: ExperimentSpec, batch: list[tuple[Any, int]]) -> Any:
            out = super().__call__(spec_, batch)
            for conv in out:
                conv["messages"][-1]["raw_data"]["teller_usage"] = by_role
            return out

    out = run_experiment(
        spec(runs=1, pattern="multi", arm="multi"),
        converse=MultiConverse(), budget=FakeBudget(1), out_root=tmp_path,
    )  # fmt: skip
    (rec,) = read_runs(out / "runs.jsonl")
    assert rec["usage_by_role"] == by_role
    single = run_experiment(
        spec(runs=1), converse=FakeConverse(), budget=FakeBudget(1), out_root=tmp_path / "s"
    )
    assert "usage_by_role" not in read_runs(single / "runs.jsonl")[0]


def test_runner_accepts_the_multi_pattern() -> None:
    from evals.runner import AGENTS, PROMPT_VERSIONS

    assert AGENTS["multi"] == "teller_multi" and PROMPT_VERSIONS["multi"] == "v003"


def test_runner_labels_single_runs_with_the_live_prompt_version() -> None:
    from evals.runner import PROMPT_VERSIONS
    from teller.config import Settings

    assert PROMPT_VERSIONS["single"] == Settings(model_mode="live").single_agent()["prompt_version"]


def test_make_case_pattern(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TELLER_CASE_PATTERN", raising=False)
    assert case_cli.pattern() == "single"
    monkeypatch.setenv("TELLER_CASE_PATTERN", "multi")
    assert case_cli.pattern() == "multi"
    monkeypatch.setenv("TELLER_CASE_PATTERN", "nonsense")
    assert case_cli.pattern() == "single"


def _capture_main(monkeypatch: pytest.MonkeyPatch, argv: list[str]) -> ExperimentSpec:
    from evals import runner

    seen: list[ExperimentSpec] = []

    def fake(spec: ExperimentSpec, **kw: Any) -> Path:
        seen.append(spec)
        raise Refused("captured")

    monkeypatch.setattr(runner, "run_experiment", fake)
    assert runner.main(argv) == 2
    return seen[0]


def test_runner_passes_the_retriever(monkeypatch: pytest.MonkeyPatch) -> None:
    argv = ["--experiment", "x", "--arm", "a", "--pattern", "single", "--row", "pilot",
            "--runs", "1", "--retriever", "kb_search"]  # fmt: skip
    assert _capture_main(monkeypatch, argv).retriever == "kb_search"
    argv = argv[:-2]
    assert _capture_main(monkeypatch, argv).retriever == ""


def test_runner_takes_its_runs_from_the_sizing_file(
    monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    """Decision 196: make gate-rerun passes no --runs; the row's sizing entry gives 2."""
    spec = _capture_main(monkeypatch, ["--experiment", "gate", "--arm", "dev", "--pattern",
                                       "single", "--row", "gate_rerun_m6"])  # fmt: skip
    assert spec.runs == 2 and len(spec.cases) == 24
    assert "24 cases x 2 runs = 48" in capsys.readouterr().out
    spec = _capture_main(monkeypatch, ["--experiment", "nightly", "--arm", "x", "--pattern",
                                       "single", "--row", "gate_rerun_m6", "--runs", "1"])  # fmt: skip  # noqa: E501
    assert spec.runs == 1, "an explicit --runs still wins"
