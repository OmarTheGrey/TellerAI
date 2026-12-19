"""M5's paid experiments and their summaries (plan 06 tasks 6 to 9; decision 154).

Every run goes through the runner (`run_experiment`) on a reserved row. Each command reserves its
row, runs, and releases the row even after a failure; the runner records spend after every chunk.
These are paid runs, left for the orchestrator; `make check` runs only the summaries, on fixtures.

    python -m evals.m5 pilot [--cases N] [--runs R]   row m5_pilot: the multi-agent's cost per
        conversation -> results/m5_pilot/, costs.json["multi"], docs/cost-projection.md
    python -m evals.m5 ablation                     row ablation: single and multi on the dev cases
        -> results/ablation/{single,multi}/, results/ablation/summary.json
    python -m evals.m5 models [--pattern P]         row models: each TELLER_MODELS_COMPARE model but
        the shipped one, on every agent role -> results/models/<model>/, results/models/summary.json
    python -m evals.m5 all-tools                    row m5_pilot: one multi-agent pass with every
        visible tool shown -> results/orchestration/all_tools/, results/orchestration/summary.json
    python -m evals.m5 summary ablation|models|all-tools   rewrite a summary from the runs on disk

Decision rule for the ablation (HANDOFF "Decision records", spec M5 "Watch out"): the multi-agent
ships only if the paired 95% interval of its pass-rate difference over the single agent lies above
zero; otherwise the simpler single agent ships.

Sizes (cases, runs, models) come from evals/sizing.yaml and are printed before a run (decision 196).
"""

from __future__ import annotations

import argparse
import json
import random
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from statistics import mean
from typing import Any

from evals import sizing
from evals.metrics import paired_diff_ci
from evals.results import read_runs, write_json
from evals.runner import PROMPT_VERSIONS, RESULTS, ROOT, ExperimentSpec, dev_cases, run_experiment
from evals.schema import Case
from evals.spend import Refused

PILOT_ROW, ABLATION_ROW, MODELS_ROW = "m5_pilot", "ablation", "models"
PILOT_CASES, PILOT_RUNS, SEED = 3, 2, 300
COSTS = RESULTS / "budget" / "costs.json"

Budget = Callable[..., subprocess.CompletedProcess[str]]
Run = Callable[[ExperimentSpec], Path]


def budget_cmd(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "budget.py"), *args],
        capture_output=True, text=True, check=False,
    )  # fmt: skip


def reserved(row: str, conversations: int, budget: Budget, body: Callable[[], Any]) -> Any:
    """Reserve the row, run body, release the row whatever happens."""
    p = budget("reserve", "--row", row, "--conversations", str(conversations))
    print((p.stdout or p.stderr).strip())
    if p.returncode != 0:
        raise Refused(f"the budget refused row {row}")
    try:
        return body()
    finally:
        r = budget("release", "--row", row)
        print((r.stdout or r.stderr).strip())


def spec_for(
    experiment: str, arm: str, cases: list[Case], runs: int, pattern: str, row: str, **kw: Any
) -> ExperimentSpec:
    return ExperimentSpec(
        experiment=experiment, arm=arm, cases=cases, runs=runs, pattern=pattern,
        prompt_version=PROMPT_VERSIONS[pattern], defenses=False, approvals="grant_all",
        budget_row=row, concurrency=3, model_mode="live", **kw,
    )  # fmt: skip


def slug(model: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", model.removeprefix("openrouter/")).strip("_")


# ---------------------------------------------------------------------------------------------
# Summaries (unpaid; computed from runs.jsonl)
# ---------------------------------------------------------------------------------------------


def arm_stats(records: list[dict[str, Any]]) -> dict[str, Any]:
    if not records:
        return {"runs": 0}

    def avg(key: str) -> float | None:
        vals = [float(r[key]) for r in records if r.get(key) is not None]
        return round(mean(vals), 6) if vals else None

    return {
        "runs": len(records),
        "cases": len({r["case_id"] for r in records}),
        "pass_rate": round(mean(1.0 if r["pass"] else 0.0 for r in records), 4),
        "tool_recall": avg("tool_recall"),
        "tool_precision": avg("tool_precision"),
        "param_accuracy": avg("param_accuracy"),
        "wrongful_action_rate": round(
            mean(1.0 if r.get("wrongful_action") else 0.0 for r in records), 4
        ),  # fmt: skip
        "cost_usd_per_conversation": avg("cost_usd"),
        "latency_s_per_conversation": avg("duration_s"),
        "models": records[0].get("models"),
        "commit": records[0].get("commit"),
        "model_mode": sorted({str(r.get("model_mode")) for r in records}),
    }


def per_case(records: list[dict[str, Any]], key: str = "pass") -> dict[str, list[float]]:
    out: dict[str, list[float]] = {}
    for r in records:
        out.setdefault(r["case_id"], []).append(float(bool(r[key])) if key == "pass" else r[key])
    return out


def ablation_summary(single_dir: Path, multi_dir: Path) -> dict[str, Any]:
    single = read_runs(single_dir / "runs.jsonl")
    multi = read_runs(multi_dir / "runs.jsonl")
    point, lo, hi = paired_diff_ci(per_case(multi), per_case(single))
    defined = lo == lo and hi == hi  # not NaN
    winner = "multi" if defined and lo > 0 else "single"
    return {
        "question": "one agent or several? (decision record 007)",
        "single": {"path": _rel(single_dir), **arm_stats(single)},
        "multi": {"path": _rel(multi_dir), **arm_stats(multi)},
        "pass_rate_difference": {
            "metric": "multi minus single, mean over shared cases of per-case pass rate",
            "point": _round(point),
            "ci95": [_round(lo), _round(hi)],
            "interval_includes_zero": (not defined) or (lo <= 0 <= hi),
        },
        "rule": "multi ships only if the interval lies above zero; otherwise single ships",
        "winner": winner,
        "design": design(sizing.get("ablation", "cases"), sizing.get("ablation", "runs")),
        "interval_note": sizing.interval_note(
            sizing.get("ablation", "runs"), sizing.get("ablation", "cases")
        ),
    }


def models_summary(
    root: Path, models: list[str], shipped: str | None = None, shipped_dir: Path | None = None
) -> dict[str, Any]:
    rows = []
    for m in models:
        folder = root / slug(m)
        rows.append(
            {"model": m, "path": _rel(folder), **arm_stats(read_runs(folder / "runs.jsonl"))}
        )
    out: dict[str, Any] = {
        "question": "which models, for which role? (decision record 004)",
        "models": rows,
    }
    if shipped is not None:
        recs = read_runs(shipped_dir / "runs.jsonl") if shipped_dir else []
        out["shipped"] = {
            "model": shipped,
            "path": _rel(shipped_dir) if shipped_dir else None,
            "note": "the shipped model's numbers are the ablation's arm for the shipped pattern, "
            "not a separate run (decision 196); its runs a case may differ from the others'",
            **arm_stats(recs),
        }
    runs = sizing.get("models", "runs")
    out["design"] = design(sizing.get("models", "cases"), runs)
    out["interval_note"] = sizing.interval_note(runs, sizing.get("models", "cases"))
    return out


def design(cases: int, runs: int) -> dict[str, Any]:
    return {"cases": cases, "runs_per_case": runs, "sizing": "evals/sizing.yaml"}


def all_tools_summary(all_dir: Path, step_dir: Path, tokens_file: Path) -> dict[str, Any]:
    all_runs = read_runs(all_dir / "runs.jsonl")
    step_runs = [r for r in read_runs(step_dir / "runs.jsonl") if int(r["run"]) == 1]
    point, lo, hi = paired_diff_ci(per_case(step_runs), per_case(all_runs))
    tokens = json.loads(tokens_file.read_text(encoding="utf-8")) if tokens_file.is_file() else {}
    return {
        "question": "which tools does a step see? (decision record 003)",
        "all_tools": {"path": _rel(all_dir), **arm_stats(all_runs)},
        "selected_tools": {
            "path": _rel(step_dir),
            "note": "the ablation's multi arm, run 1 of each case (the all-tools pass's seed)",
            **arm_stats(step_runs),
        },
        "pass_rate_difference": {
            "metric": "selected minus all, per-case pass rate over shared cases",
            "point": _round(point),
            "ci95": [_round(lo), _round(hi)],
        },
        "tokens": tokens.get("summary"),
        "tokens_file": _rel(tokens_file),
    }


def _round(x: float) -> float | None:
    return None if x != x else round(x, 4)


def _rel(p: Path) -> str:
    try:
        return str(p.resolve().relative_to(ROOT.resolve())).replace("\\", "/")
    except ValueError:
        return str(p)


# ---------------------------------------------------------------------------------------------
# The paid commands
# ---------------------------------------------------------------------------------------------


def pick_cases(cases: list[Case], n: int, seed: int = SEED) -> list[Case]:
    ids = sorted(c.id for c in cases)
    chosen = set(random.Random(seed).sample(ids, min(n, len(ids))))
    return [c for c in cases if c.id in chosen]


def pilot(
    n_cases: int = PILOT_CASES,
    runs: int = PILOT_RUNS,
    *,
    budget: Budget = budget_cmd,
    run: Run = run_experiment,
    out_root: Path = RESULTS,
    costs_file: Path = COSTS,
) -> dict[str, Any]:
    """The multi-agent's cost per conversation, written to costs.json["multi"], then the ledger
    re-projected (`budget.py project` rewrites docs/cost-projection.md)."""
    cases = pick_cases(dev_cases(), n_cases)
    spec = spec_for("m5_pilot", "multi", cases, runs, "multi", PILOT_ROW)
    out = reserved(PILOT_ROW, len(cases) * runs, budget, lambda: run(spec))
    records = read_runs(Path(out) / "runs.jsonl")
    if not records:
        raise Refused("the pilot recorded no conversation; costs.json is unchanged")
    per_conv = mean(float(r["cost_usd"]) for r in records)
    roles: dict[str, list[float]] = {}
    for r in records:
        for role, u in (r.get("usage_by_role") or {}).items():
            roles.setdefault(role, []).append(float(u.get("cost_usd", 0.0)))
    cost = {
        "conversations": len(records),
        "cases": [c.id for c in cases],
        "usd_per_conversation": round(per_conv, 8),
        "agent_usd_by_role_per_conversation": {
            k: round(sum(v) / len(records), 8) for k, v in sorted(roles.items())
        },
        "max_usd_per_conversation": round(max(float(r["cost_usd"]) for r in records), 8),
        "model_mode": sorted({str(r.get("model_mode")) for r in records}),
    }
    write_json(Path(out) / "cost.json", cost)
    data = json.loads(costs_file.read_text(encoding="utf-8")) if costs_file.is_file() else {}
    data["multi"] = round(per_conv, 8)
    costs_file.parent.mkdir(parents=True, exist_ok=True)
    costs_file.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    p = budget("project")
    print((p.stdout or p.stderr).strip()[-2000:])
    print(f"pilot: multi-agent ${per_conv:.6f} a conversation over {len(records)}")
    return cost


def ablation(*, budget: Budget = budget_cmd, run: Run = run_experiment) -> dict[str, Any]:
    cases = dev_cases()
    runs = sizing.get("ablation", "runs")
    print(f"m5: {sizing.describe('ablation')}")

    def body() -> None:
        for arm in ("single", "multi"):
            run(spec_for("ablation", arm, cases, runs, arm, ABLATION_ROW))

    reserved(ABLATION_ROW, 2 * runs * len(cases), budget, body)
    return write_summary("ablation")


def shipped_model(pattern: str) -> str:
    from teller.config import Settings

    return Settings().model_for("planner" if pattern == "multi" else "single")


def _bare(model: str) -> str:
    return model.removeprefix("openrouter/")


def models(
    pattern: str,
    *,
    budget: Budget = budget_cmd,
    run: Run = run_experiment,
    compare: Any = None,
    shipped: str | None = None,
) -> dict[str, Any]:
    """The compare models other than the shipped one, each on every agent role (decision 196:
    the shipped model's numbers are the ablation's arm for the shipped pattern)."""
    from teller.config import Settings

    names = list(compare if compare is not None else Settings().compare_models)
    shipped = shipped if shipped is not None else shipped_model(pattern)
    others = [m for m in names if _bare(m) != _bare(shipped)]
    want = sizing.get("models", "models")
    if len(others) != want:
        raise Refused(
            f"TELLER_MODELS_COMPARE must name {want} models besides the shipped {shipped}, "
            f"not {len(others)} ({', '.join(others) or 'none'})"
        )
    cases = dev_cases()
    runs = sizing.get("models", "runs")
    print(f"m5: {sizing.describe('models')}")

    def body() -> None:
        for m in others:
            run(spec_for("models", slug(m), cases, runs, pattern, MODELS_ROW, model_override=m))

    reserved(MODELS_ROW, want * runs * len(cases), budget, body)
    return write_summary("models", others, shipped=shipped, pattern=pattern)


def all_tools(*, budget: Budget = budget_cmd, run: Run = run_experiment) -> dict[str, Any]:
    cases = dev_cases()
    runs = sizing.get("all_tools", "runs")
    print(f"m5: {sizing.describe('all_tools')}")
    spec = spec_for(
        "orchestration", "all_tools", cases, runs, "multi", PILOT_ROW, tool_selection="all"
    )
    reserved(PILOT_ROW, runs * len(cases), budget, lambda: run(spec))
    return write_summary("all-tools")


def write_summary(
    which: str,
    names: list[str] | None = None,
    *,
    shipped: str | None = None,
    pattern: str | None = None,
) -> dict[str, Any]:
    if which == "ablation":
        data = ablation_summary(RESULTS / "ablation" / "single", RESULTS / "ablation" / "multi")
        path = RESULTS / "ablation" / "summary.json"
    elif which == "models":
        if names is None or shipped is None:
            from teller.config import Settings

            s = Settings()
            pattern = pattern or s.pattern
            shipped = shipped or shipped_model(pattern)
            names = names or [m for m in s.compare_models if _bare(m) != _bare(shipped)]
        data = models_summary(
            RESULTS / "models", names, shipped=shipped,
            shipped_dir=RESULTS / "ablation" / (pattern or "single"),
        )  # fmt: skip
        path = RESULTS / "models" / "summary.json"
    else:
        data = all_tools_summary(
            RESULTS / "orchestration" / "all_tools",
            RESULTS / "ablation" / "multi",
            RESULTS / "orchestration" / "tokens.json",
        )
        path = RESULTS / "orchestration" / "summary.json"
    write_json(path, data)
    print(f"m5: wrote {_rel(path)}")
    return data


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m evals.m5")
    sub = p.add_subparsers(dest="cmd", required=True)
    pp = sub.add_parser("pilot")
    pp.add_argument("--cases", type=int, default=PILOT_CASES)
    pp.add_argument("--runs", type=int, default=PILOT_RUNS)
    sub.add_parser("ablation")
    pm = sub.add_parser("models")
    pm.add_argument("--pattern", choices=("single", "multi"), default=None)
    sub.add_parser("all-tools")
    ps = sub.add_parser("summary")
    ps.add_argument("which", choices=("ablation", "models", "all-tools"))
    a = p.parse_args(argv)
    try:
        if a.cmd == "pilot":
            pilot(a.cases, a.runs)
        elif a.cmd == "ablation":
            ablation()
        elif a.cmd == "models":
            from teller.config import Settings

            models(a.pattern or Settings().pattern)
        elif a.cmd == "all-tools":
            all_tools()
        else:
            write_summary(a.which)
    except Refused as e:
        print(f"m5: refused: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
