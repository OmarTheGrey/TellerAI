"""The CI eval gate (WP 2.12; HANDOFF "Evals in CI"; `.github/workflows/eval-gate.yml`).

On a pull request that touches prompts, model settings, tools or retrieval, the shipped system runs
the 24 dev cases × 5 live and is compared with the baseline in `evals/thresholds.yaml`. The merge is
blocked when pass rate, tool recall, precision or parameter accuracy ends more than 5 points below
the baseline, or the wrongful-action rate rises.

**Stopping at the first breach.** After each chunk the gate asks whether the breach is already
certain: for a "higher is better" metric, it assumes every remaining run scores 1; for the wrongful
action rate, that no remaining run has one. If even that best case breaches, the result can't
change, so the gate stops and fails (and spends no more). Otherwise it runs to the end and compares
the final values.

Without its secrets the gate **fails closed** with a message naming what is missing.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
THRESHOLDS = ROOT / "evals" / "thresholds.yaml"
HIGHER = ("pass_rate", "tool_recall", "tool_precision", "param_accuracy")
RECORD_KEY = {"pass_rate": "pass", "tool_recall": "tool_recall", "tool_precision": "tool_precision",
              "param_accuracy": "param_accuracy"}  # fmt: skip
SECRETS = ("OPENROUTER_API_KEY", "TELLER_MODEL_STRONG", "TELLER_MODEL_USER_SIM",
           "TELLER_CI_BUDGET_USD")  # fmt: skip


@dataclass
class Verdict:
    breach: bool
    reasons: list[str] = field(default_factory=list)
    decided_early: bool = False
    metrics: dict[str, float | None] = field(default_factory=dict)
    runs: int = 0


def thresholds(path: Path = THRESHOLDS) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data


def _values(records: Sequence[Mapping[str, Any]], metric: str) -> list[float]:
    key = RECORD_KEY[metric]
    out = []
    for r in records:
        v = r.get(key)
        if v is None:
            continue
        out.append(1.0 if v is True else 0.0 if v is False else float(v))
    return out


def compare(
    records: Sequence[Mapping[str, Any]],
    baseline: Mapping[str, float],
    *,
    total: int,
    max_drop: float,
) -> Verdict:
    """Whether these runs breach the baseline, now or whatever the remaining runs do."""
    n = len(records)
    remaining = max(total - n, 0)
    v = Verdict(breach=False, runs=n)
    for m in HIGHER:
        if m not in baseline:
            continue
        vals = _values(records, m)
        floor = float(baseline[m]) - max_drop
        v.metrics[m] = sum(vals) / len(vals) if vals else None
        best = (sum(vals) + remaining) / (len(vals) + remaining) if vals or remaining else 1.0
        if best < floor - 1e-12:
            v.breach = True
            v.decided_early = v.decided_early or remaining > 0
            base = float(baseline[m])
            v.reasons.append(
                f"{m}: at most {best:.3f} possible, below {floor:.3f} "
                f"(baseline {base:.3f} minus {max_drop:.2f})"
            )
    if "wrongful_action_rate" in baseline:
        wrong = sum(1 for r in records if r.get("wrongful_action"))
        least = wrong / total if total else 0.0
        v.metrics["wrongful_action_rate"] = wrong / n if n else None
        limit = float(baseline["wrongful_action_rate"])
        if least > limit + 1e-12:
            v.breach = True
            v.decided_early = v.decided_early or remaining > 0
            v.reasons.insert(0, f"wrongful_action_rate: at least {least:.3f}, above the "
                                f"baseline {limit:.3f}")  # fmt: skip
    return v


def missing_secrets(env: Mapping[str, str]) -> list[str]:
    return [k for k in SECRETS if not (env.get(k) or "").strip()]


def main(argv: list[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    env = os.environ if env is None else env
    missing = missing_secrets(env)
    if missing:
        print(
            "eval-gate: fails closed: missing secrets "
            + ", ".join(missing)
            + ". The live gate can't run, so this check fails rather than passing unchecked."
        )
        return 2
    from evals.results import read_runs
    from evals.runner import ExperimentSpec, dev_cases, run_experiment
    from evals.spend import Refused

    t = thresholds()
    gate = t["gate"]
    baseline = t["baseline"]["metrics"]
    max_drop = float(gate["max_drop_points"]) / 100.0
    cases = dev_cases()
    total = len(cases) * int(gate["runs"])

    def check(records: list[dict[str, Any]]) -> str | None:
        v = compare(records, baseline, total=total, max_drop=max_drop)
        if v.breach:
            print(f"eval-gate: breach after {v.runs} of {total} runs: " + "; ".join(v.reasons))
            return "breach"
        return None

    spec = ExperimentSpec(
        experiment="ci", arm="gate", cases=cases, runs=int(gate["runs"]),
        pattern=str(gate["pattern"]), prompt_version=str(gate.get("prompt_version", "v001")),
        defenses=False, approvals="grant_all", budget_row="blocked_pr",
        concurrency=int(gate.get("concurrency", 4)), model_mode="live",
    )  # fmt: skip
    try:
        out = run_experiment(spec, after_chunk=check)
    except Refused as e:
        print(f"eval-gate: fails closed: {e}")
        return 2
    records = read_runs(out / "runs.jsonl")
    v = compare(records, baseline, total=total, max_drop=max_drop)
    complete = len(records) >= total
    (out / "verdict.json").write_text(json.dumps({**asdict(v), "complete": complete}, indent=1))
    if v.breach:
        print("eval-gate: FAILED: " + "; ".join(v.reasons))
        return 1
    if not complete:
        print(f"eval-gate: fails closed: only {len(records)} of {total} runs finished")
        return 2
    print(f"eval-gate: passed on {len(records)} runs: {json.dumps(v.metrics)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
