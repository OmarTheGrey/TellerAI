"""`make record SET=ci12`: re-record a recording set (paid; row `rerecord_small`, reserved first).

Only `ci12` exists in M2: the 12 CI cases from `evals/thresholds.yaml`, once each, under the current
defaults (single agent, prompt v009, the configured retriever, defenses off). `e2e` arrives with
the web app's Playwright flows in M9.
"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

from evals.record import record_cases
from evals.schema import load_case
from evals.spend import Refused

ROOT = Path(__file__).resolve().parents[1]
PROFILES = {
    "ci12": {
        "pattern": "single",
        "prompt_version": "v009",  # limits.yaml single_agent.recorded (decision 215)
        "retriever": "kb_search",  # as in the scored runs (decisions 212, 215)
        "defenses": False,
        "seed": 300,
    },  # fmt: skip
}


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    name = args[0] if args else ""
    if name == "traffic":  # the 320 simulator sessions, live (row sim_record_m3, reserved first)
        from simulator.run import main as simulate

        try:
            return simulate(["--live"])
        except Refused as e:
            print(f"record: refused: {e}")
            return 2
    if name not in PROFILES:
        print(f"record: unknown set {name!r}; one of {', '.join(PROFILES)}")
        return 2
    t = yaml.safe_load((ROOT / "evals" / "thresholds.yaml").read_text(encoding="utf-8"))
    cases = [load_case(ROOT / "evals" / "cases" / "dev" / f"{i}.yaml") for i in t["ci_cases"]]
    try:
        path = record_cases(name, cases, "rerecord_small", PROFILES[name])
    except Refused as e:
        print(f"record: refused: {e}")
        return 2
    print(f"record: {name}: {len(cases)} cases recorded to {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
