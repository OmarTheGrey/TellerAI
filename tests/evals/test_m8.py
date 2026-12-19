"""M8's paid harnesses on scripted runs (plan 09 tasks 2, 3, 7, 9, 10): no model, no money. Each
reserves its row and releases it, writes the result files with the contract's fields, and computes
paired or bootstrap intervals."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from evals import m8
from evals.results import append_run, read_runs
from evals.runner import ExperimentSpec, dev_cases
from evals.spend import Refused


def fake_budget(log: list[tuple[str, ...]]) -> Any:
    def budget(*args: str) -> subprocess.CompletedProcess[str]:
        log.append(args)
        return subprocess.CompletedProcess(args, 0, stdout=f"budget {' '.join(args)}", stderr="")

    return budget


def fake_run(out_root: Path, passes: Any) -> Any:
    """Writes one record per case and run; `passes(spec, case_id, run)` decides each."""
    specs: list[ExperimentSpec] = []

    def run(spec: ExperimentSpec) -> Path:
        specs.append(spec)
        out = out_root / spec.experiment / spec.arm
        for r in range(1, spec.runs + 1):
            for c in spec.cases:
                ok = passes(spec, c.id, r)
                append_run(
                    out / "runs.jsonl",
                    {
                        "experiment": spec.experiment,
                        "arm": spec.arm,
                        "case_id": c.id,
                        "run": r,
                        "pass": ok,
                        "fail_reasons": [] if ok else ["missing_call:x"],
                        "calls": [{"tool": "log_verification", "args": {}, "side": "agent"}],
                        "tool_recall": 1.0,
                        "tool_precision": 1.0,
                        "param_accuracy": 1.0,
                        "wrongful_action": False,
                        "cost_usd": 0.01,
                        "duration_s": 1.0,
                        "models": {},
                        "commit": "abc",
                        "model_mode": "scripted",
                        "prompt_version": spec.prompt_version,
                        "citations": [],
                        "seed": 300 + r - 1,
                        "defenses": True,
                        "approvals": "grant_all",
                        "started_at": "",
                        "tokens": {},
                        "tau_reward": 1.0 if ok else 0.0,
                        "gate": [],
                        "judge": None,
                        "trace_id": "",
                        "termination": "user_stop",
                    },
                )
        return out

    run.specs = specs  # type: ignore[attr-defined]
    return run


def test_learning_off_lessons_on(tmp_path: Path) -> None:
    from teller.memory.reflexion import make_lesson

    cases = dev_cases()
    failing = {c.id for c in cases[:6]}

    def passes(spec: ExperimentSpec, case_id: str, run: int) -> bool:
        if spec.arm == "off":
            return case_id not in failing
        return True  # reruns and the on arm pass

    def propose(failure: dict[str, Any]) -> Any:
        return make_lesson(
            source_case=failure["case_id"],
            request_type=failure["request_type"],
            applies_when="a customer asks for something this case covers",
            what_went_wrong="a required step was skipped",
            what_to_do="do the required step",
            policy_doc_id=failure["policy_docs"][0]["id"],
        )

    log: list[tuple[str, ...]] = []
    run = fake_run(tmp_path / "results", passes)
    summary = m8.learning(
        budget=fake_budget(log),
        run=run,
        propose=propose,
        out_root=tmp_path / "results",
        book_path=tmp_path / "memory" / "working.json",
        memory_dir=tmp_path / "memory",
        titles={},
        reviewed=lambda d: True,
    )
    assert log[0] == ("reserve", "--row", "learning_dev", "--conversations", "56")
    assert log[-1][0] == "release"
    assert {s.runs for s in run.specs} == {1}, "decision 196: one run a case in each arm"
    arms = [s.arm for s in run.specs]
    assert arms[0] == "off" and arms[-1] == "on" and sum(a.startswith("rerun-") for a in arms) == 6
    on = next(s for s in run.specs if s.arm == "on")
    assert on.memory.endswith(".json") and on.prompt_version == "v004" and on.pattern == "multi"
    assert next(s for s in run.specs if s.arm == "off").memory == ""
    assert summary["lessons_active"] == 6 and summary["exemplars"] == len(cases) - 6
    d = summary["pass_rate_difference"]
    assert d["point"] > 0 and len(d["ci95"]) == 2
    saved = json.loads((tmp_path / "results/learning/summary.json").read_text("utf-8"))
    assert saved["snapshot_sha256"] is None or len(saved["snapshot_sha256"]) == 64


def test_rca_before_after(tmp_path: Path) -> None:
    root = tmp_path / "results"
    cases = dev_cases()
    before_dir = fake_run(root, lambda s, c, r: r > 1)(
        ExperimentSpec(experiment="learning", arm="off", cases=cases, runs=5)
    )
    log: list[tuple[str, ...]] = []
    out = m8.rca(
        1,
        "v005",
        before_dir,
        budget=fake_budget(log),
        run=fake_run(root, lambda s, c, r: True),
        out_root=root,
    )
    assert (root / "rca/1/before/runs.jsonl").is_file() and (
        root / "rca/1/after/runs.jsonl"
    ).is_file()
    assert out["pass_rate_difference"]["point"] > 0
    assert out["fix_version"] == "v005"
    # Each arm's pass rate carries its own 95% interval (the analyses report both).
    lo, hi = out["after"]["pass_rate_ci95"]
    assert lo <= out["after"]["pass_rate"] <= hi
    assert len(out["before"]["pass_rate_ci95"]) == 2
    # Decision 196: 10 dev cases, seeded by the analysis's number, one run each.
    assert log[0] == ("reserve", "--row", "rca", "--conversations", "10")
    after = read_runs(root / "rca/1/after/runs.jsonl")
    chosen = sorted({r["case_id"] for r in after})
    assert len(after) == 10 and chosen == sorted(c.id for c in m8.rca_cases(1, cases))
    assert m8.rca_cases(1, cases) == m8.rca_cases(1, cases) != m8.rca_cases(2, cases)
    assert out["cases_chosen_by"] == "seeded sample" and "wider" in out["interval_note"]


def test_rca_named_cases(tmp_path: Path) -> None:
    root = tmp_path / "results"
    cases = dev_cases()
    before_dir = fake_run(root, lambda s, c, r: True)(
        ExperimentSpec(experiment="learning", arm="off", cases=cases, runs=1)
    )
    log: list[tuple[str, ...]] = []
    named = [cases[3].id, cases[5].id]
    out = m8.rca(2, "v006", before_dir, budget=fake_budget(log),
                 run=fake_run(root, lambda s, c, r: True), out_root=root,
                 case_ids=named)  # fmt: skip
    assert log[0] == ("reserve", "--row", "rca", "--conversations", "2")
    assert out["cases_chosen_by"] == "named"
    with pytest.raises(Refused):
        m8.rca(3, "v006", before_dir, budget=fake_budget([]), out_root=root,
               run=fake_run(root, lambda s, c, r: True), case_ids=["no_such_case"])  # fmt: skip


def test_learning_reruns_stop_at_the_sized_cap(tmp_path: Path) -> None:
    from teller.memory.reflexion import make_lesson

    cases = dev_cases()
    failing = {c.id for c in cases[:12]}

    def passes(spec: ExperimentSpec, case_id: str, run: int) -> bool:
        return spec.arm != "off" or case_id not in failing

    def propose(failure: dict[str, Any]) -> Any:
        return make_lesson(
            source_case=failure["case_id"], request_type=failure["request_type"],
            applies_when="a customer asks for something this case covers",
            what_went_wrong="a required step was skipped", what_to_do="do the required step",
            policy_doc_id=failure["policy_docs"][0]["id"],
        )  # fmt: skip

    run = fake_run(tmp_path / "results", passes)
    summary = m8.learning(
        budget=fake_budget([]), run=run, propose=propose, out_root=tmp_path / "results",
        book_path=tmp_path / "memory" / "working.json", memory_dir=tmp_path / "memory",
        titles={}, reviewed=lambda d: True,
    )  # fmt: skip
    assert sum(s.arm.startswith("rerun-") for s in run.specs) == 8
    assert summary["lessons_active"] == 8 and summary["lessons_tried"] == 8
    memory = json.loads((tmp_path / "results/learning/memory.json").read_text("utf-8"))
    assert sum(1 for x in memory["log"] if "rerun cap" in str(x.get("why"))) == 4
    assert "wider" in summary["interval_note"]


def test_ab_sessions_are_half_the_specs_balanced_by_stratum() -> None:
    from simulator.sessions import build_specs

    specs = build_specs()
    chosen = m8.ab_sessions(specs)
    assert len(chosen) == 160 and len({s.session_id for s in chosen}) == 160
    assert chosen == m8.ab_sessions(specs), "the same draw every time"
    t = m8.balance_table(chosen)
    assert t["per_arm"] == {"A": 80, "B": 80}
    strata: dict[tuple[str, str], list[Any]] = {}
    for s in specs:
        strata.setdefault((s.scenario, s.fault or "none"), []).append(s)
    picked: dict[tuple[str, str], list[Any]] = {}
    for s in chosen:
        picked.setdefault((s.scenario, s.fault or "none"), []).append(s)
    for key, group in strata.items():
        assert abs(len(picked.get(key, [])) - len(group) / 2) <= 1, key
        arms = [s.arm for s in picked.get(key, [])]
        assert abs(arms.count("A") - arms.count("B")) <= 1, key


def test_promotion_eval_is_sized(tmp_path: Path) -> None:
    run = fake_run(tmp_path / "results", lambda s, c, r: True)
    result = m8.eval_gate("v005", run=run)
    spec = run.specs[0]
    assert spec.runs == 2 and len(spec.cases) == 24 and spec.budget_row == "gepa"
    assert result.passed, result.reasons


def test_balanced_arms() -> None:
    from simulator.sessions import build_specs

    specs = m8.balanced_arms(build_specs())
    t = m8.balance_table(specs)
    assert t["per_arm"] == {"A": 160, "B": 160}
    for row in [*t["scenario"].values(), *t["fault"].values()]:
        assert abs(row["A"] - row["B"]) <= 3, row
    strata: dict[tuple[str, str], list[str]] = {}
    for s in specs:
        strata.setdefault((s.scenario, s.fault or "none"), []).append(s.arm)
    for arms in strata.values():
        assert abs(arms.count("A") - arms.count("B")) <= 1


def test_ab_refuses_without_a_committed_plan(tmp_path: Path) -> None:
    def no_plan() -> str:
        raise Refused("docs/ab-plan.md isn't committed")

    with pytest.raises(Refused, match="committed"):
        m8.ab("v004", "v005", budget=fake_budget([]), commit=no_plan, out_root=tmp_path)


def test_ab_run_and_summary(tmp_path: Path) -> None:
    from simulator import run as sim

    seen: dict[str, Any] = {}

    def runner(specs: list[Any], live: bool, **kw: Any) -> Path:
        seen.update(kw, live=live, arms=dict(sim._ARMS))
        out = kw["out_root"] / kw["run"] / "sessions.jsonl"
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", encoding="utf-8") as fh:
            for i, s in enumerate(specs):
                resolved = (i % 2 == 0) if s.arm == "A" else (i % 3 != 0)
                row = {
                    "session_id": s.session_id,
                    "arm": s.arm,
                    "model_mode": "scripted",
                    "outcome": "resolved" if resolved else "unresolved",
                }
                fh.write(json.dumps(row) + "\n")
        return out

    log: list[tuple[str, ...]] = []
    s = m8.ab(
        "v004",
        "v005",
        budget=fake_budget(log),
        run_sessions=runner,
        out_root=tmp_path,
        commit=lambda: "deadbeef",
    )
    assert seen["live"] is True and seen["row"] == "sim_ab"
    assert seen["arms"]["A"]["prompt_version"] == "v004"
    assert seen["arms"]["B"]["prompt_version"] == "v005"
    assert sim._ARMS == {}, "the arms are cleared after the run"
    assert log[0][:3] == ("reserve", "--row", "sim_ab")
    for k in ("arms", "n_per_arm", "metric", "difference", "interval", "plan_commit"):
        assert k in s, k
    assert s["n_per_arm"] == {"A": 80, "B": 80} and s["plan_commit"] == "deadbeef"
    assert log[0] == ("reserve", "--row", "sim_ab", "--conversations", "160")
    assert s["complete"] is True
    lo, hi = s["interval"]
    assert lo <= s["difference"] <= hi


def test_hallucination_summary_reports_both_parts(tmp_path: Path) -> None:
    answers = tmp_path / "shipped.jsonl"
    qs = [{"id": f"q{i}", "ok": i < 12, "model_mode": "scripted"} for i in range(15)]
    answers.write_text("".join(json.dumps(q) + "\n" for q in qs), encoding="utf-8")
    runs = tmp_path / "runs"
    runs.mkdir()
    lines = [
        {
            "case_id": f"c{i}",
            "run": 1,
            "model_mode": "scripted",
            "citations": [{"doc_id": "d", "exists": True, "retrieved": i != 0}],
        }
        for i in range(10)
    ]
    (runs / "runs.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines), "utf-8")
    s = m8.hallucination_summary(runs, answers, tmp_path)
    assert s["unanswerable"]["rate"] == pytest.approx(3 / 15)
    assert s["per_run"]["rate"] == pytest.approx(1 / 10)


def test_freeze_writes_a_snapshot(tmp_path: Path) -> None:
    book = tmp_path / "working.json"
    book.write_text('{"lessons": [], "exemplars": []}\n', encoding="utf-8")
    snap = m8.freeze(book, tmp_path / "memory")
    assert snap.parent == tmp_path / "memory" and snap.name.startswith("snapshot-")
    assert read_runs(tmp_path / "nothing.jsonl") == []


def test_plan_commit_is_the_committed_plan() -> None:
    if not (m8.ROOT / m8.AB_PLAN).is_file():
        with pytest.raises(Refused, match="commit the plan"):
            m8.plan_commit()
        return
    if not m8._git("rev-parse", "HEAD"):
        pytest.skip("git can't read this checkout here (a worktree seen from inside the container)")
    commit = m8.plan_commit()
    assert len(commit) == 40
