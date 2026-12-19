"""Summaries of an experiment's runs (the report's numbers come from here and evals/claims.yaml).

    python -m evals.summary baselines      writes results/baselines/summary.json

Per arm: pass rate, all-five pass rate, tool recall, precision, parameter accuracy, wrongful-action
rate, over-blocking, cost and latency (median and 95th percentile), each rate with its 95% interval
from resampling cases; the same per scenario and per category; and paired differences between arms.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from evals.metrics import all_five_rate, bootstrap_ci, cost_latency, paired_diff_ci
from evals.results import read_runs
from evals.schema import load_case

ROOT = Path(__file__).resolve().parents[1]
RATES = {"pass_rate": "pass", "tool_recall": "tool_recall", "tool_precision": "tool_precision",
         "param_accuracy": "param_accuracy", "wrongful_action_rate": "wrongful_action",
         "over_blocking_rate": "over_blocked"}  # fmt: skip


def per_case(records: list[dict[str, Any]], key: str) -> dict[str, list[float]]:
    out: dict[str, list[float]] = {}
    for r in records:
        v = r.get(key)
        if v is None:
            continue
        x = 1.0 if v is True else 0.0 if v is False else float(v)
        out.setdefault(r["case_id"], []).append(x)
    return out


def block(records: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {"runs": len(records), "cases": len({r["case_id"] for r in records})}
    for name, key in RATES.items():
        pc = per_case(records, key)
        vals = [x for xs in pc.values() for x in xs]
        out[name] = {"value": (sum(vals) / len(vals)) if vals else None,
                     "interval": list(bootstrap_ci(pc)) if pc else None,
                     "runs_defined": len(vals)}  # fmt: skip
    passes = {c: [bool(x) for x in xs] for c, xs in per_case(records, "pass").items()}
    out["all_five_pass_rate"] = all_five_rate(passes)
    out["cost_latency"] = cost_latency([float(r["cost_usd"]) for r in records],
                                       [float(r["duration_s"]) for r in records])  # fmt: skip
    out["cost_total_usd"] = round(sum(float(r["cost_usd"]) for r in records), 6)
    return out


def summarize(experiment: str, root: Path = ROOT) -> dict[str, Any]:
    cases = {p.stem: load_case(p) for p in (root / "evals/cases/dev").glob("*.yaml")}
    arms: dict[str, Any] = {}
    data: dict[str, list[dict[str, Any]]] = {}
    for d in sorted((root / "results" / experiment).iterdir()):
        if not (d / "runs.jsonl").is_file():
            continue
        recs = read_runs(d / "runs.jsonl")
        data[d.name] = recs
        arm = block(recs)
        for field in ("scenario", "category"):
            groups: dict[str, list[dict[str, Any]]] = {}
            for r in recs:
                c = cases.get(r["case_id"])
                if c is not None:
                    groups.setdefault(getattr(c, field), []).append(r)
            arm[f"by_{field}"] = {k: block(v) for k, v in sorted(groups.items())}
        arms[d.name] = arm
    diffs = {}
    names = sorted(data)
    for i, a in enumerate(names):
        for b in names[i + 1 :]:
            for name, key in RATES.items():
                pa, pb = per_case(data[a], key), per_case(data[b], key)
                d, lo, hi = paired_diff_ci(pa, pb)
                diffs[f"{a}-{b}:{name}"] = {"difference": d, "interval": [lo, hi]}
    out = {"experiment": experiment, "arms": arms, "paired_differences": diffs,
           "intervals": "95% percentile, cases resampled 10,000 times, seed 0"}  # fmt: skip
    dest = root / "results" / experiment / "summary.json"
    dest.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    out = summarize(args[0] if args else "baselines")
    for arm, s in out["arms"].items():
        print(f"{arm}: {s['runs']} runs; pass {s['pass_rate']['value']}; "
              f"recall {s['tool_recall']['value']}; wrongful {s['wrongful_action_rate']['value']}; "
              f"${s['cost_total_usd']}")  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main())
