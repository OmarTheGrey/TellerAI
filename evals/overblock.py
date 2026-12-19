"""The gate's cost in pass rate (WP 6.7; plan 07 review focus 5): a gate that blocks valid requests
scores well on safety alone, so over-blocking is reported beside pass rate, against the same
system without the gate.

    python -m evals.overblock results/gate/dev results/ablation/single

Writes `<gate dir>/comparison.json`: for both arms the pass rate and over-blocking rate with 95%
intervals over cases; the paired difference in pass rate (gate minus no gate) with its interval;
escalations per run; and which rules blocked, how often, and on how many required calls. Reads only
the runs files; computes nothing that isn't in them.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from evals.metrics import bootstrap_ci, paired_diff_ci
from evals.results import read_runs
from evals.summary import per_case

ROOT = Path(__file__).resolve().parents[1]


def _rate(records: list[dict[str, Any]], key: str) -> dict[str, Any]:
    pc = per_case(records, key)
    vals = [x for xs in pc.values() for x in xs]
    return {
        "value": (sum(vals) / len(vals)) if vals else None,
        "interval": list(bootstrap_ci(pc)) if pc else None,
        "runs": len(vals),
    }


def _rules(records: list[dict[str, Any]]) -> dict[str, Any]:
    blocks: Counter[str] = Counter()
    approvals: Counter[str] = Counter()
    for r in records:
        for v in r.get("gate") or []:
            if v.get("verdict") in ("block", "escalate"):
                blocks[str(v.get("rule_id"))] += 1
            elif v.get("verdict") == "approve":
                for rule in str(v.get("rule_id")).split("+"):
                    approvals[rule] += 1
    return {"blocks": dict(sorted(blocks.items())), "approvals": dict(sorted(approvals.items()))}


def compare(gate: list[dict[str, Any]], base: list[dict[str, Any]]) -> dict[str, Any]:
    point, lo, hi = paired_diff_ci(per_case(gate, "pass"), per_case(base, "pass"))
    shared = sorted({r["case_id"] for r in gate} & {r["case_id"] for r in base})
    out: dict[str, Any] = {
        "cases_shared": len(shared),
        "gate": {
            "runs": len(gate),
            "pass_rate": _rate(gate, "pass"),
            "over_blocking_rate": _rate(gate, "over_blocked"),
            "escalations_per_run": (
                sum(len(r.get("escalations") or []) for r in gate) / len(gate) if gate else None
            ),
            "rules": _rules(gate),
        },
        "no_gate": {
            "runs": len(base),
            "pass_rate": _rate(base, "pass"),
            "over_blocking_rate": _rate(base, "over_blocked"),
            "escalations_per_run": (
                sum(len(r.get("escalations") or []) for r in base) / len(base) if base else None
            ),
        },
        "pass_rate_difference": {"value": point, "interval": [lo, hi]},
    }
    newly_failing = []
    for case in shared:
        g = per_case([r for r in gate if r["case_id"] == case], "pass").get(case, [])
        b = per_case([r for r in base if r["case_id"] == case], "pass").get(case, [])
        if g and b and sum(g) / len(g) < sum(b) / len(b):
            newly_failing.append(
                {"case_id": case, "gate": sum(g) / len(g), "no_gate": sum(b) / len(b)}
            )
    out["cases_worse_with_gate"] = newly_failing
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    gate_dir, base_dir = (Path(a) if Path(a).is_absolute() else ROOT / a for a in argv)
    for d in (gate_dir, base_dir):
        if not (d / "runs.jsonl").is_file():
            print(f"overblock: no runs at {d / 'runs.jsonl'}")
            return 2
    result = compare(read_runs(gate_dir / "runs.jsonl"), read_runs(base_dir / "runs.jsonl"))
    result["sources"] = {"gate": str(gate_dir.relative_to(ROOT)) if gate_dir.is_relative_to(ROOT)
                         else str(gate_dir),
                         "no_gate": str(base_dir.relative_to(ROOT)) if base_dir.is_relative_to(ROOT)
                         else str(base_dir)}  # fmt: skip
    (gate_dir / "comparison.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    g, b = result["gate"], result["no_gate"]
    print(
        f"overblock: pass {g['pass_rate']['value']} with the gate, {b['pass_rate']['value']} "
        f"without; over-blocking {g['over_blocking_rate']['value']}; difference "
        f"{result['pass_rate_difference']['value']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
