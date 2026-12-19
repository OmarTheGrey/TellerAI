"""`make record-check` (contracts section 3): replay one session per recording set under the set's
own profile and fail on any miss. No key, no money: a miss is never sent live."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import yaml

from evals.record import replay_cases, set_path
from evals.schema import load_case

ROOT = Path(__file__).resolve().parents[1]


def check_ci12() -> int:
    t = yaml.safe_load((ROOT / "evals" / "thresholds.yaml").read_text(encoding="utf-8"))
    case = load_case(ROOT / "evals" / "cases" / "dev" / f"{t['ci_cases'][0]}.yaml")
    _, misses = replay_cases("ci12", [case])
    print(f"record-check: ci12: 1 case replayed, {len(misses)} misses")
    return len(misses)


def check_traffic() -> int:
    import json

    from simulator.run import run_sessions
    from simulator.sessions import build_specs

    with tempfile.TemporaryDirectory() as tmp:
        out = run_sessions(
            build_specs()[:1], live=False, run="record-check", concurrency=1, out_root=Path(tmp)
        )
        rows = [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines() if x.strip()]
    missed = sum(1 for r in rows if r.get("miss") or r.get("error"))
    print(f"record-check: traffic: {len(rows)} session replayed, {missed} with a miss or error")
    return missed if rows else 1


def main() -> int:
    bad = 0
    for name, check in (("ci12", check_ci12), ("traffic", check_traffic)):
        if not set_path(name).exists():
            print(f"record-check: {name}: no recording set at {set_path(name).relative_to(ROOT)}")
            bad += 1
            continue
        bad += check()
    print("record-check: " + ("pass" if bad == 0 else "FAIL"))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
