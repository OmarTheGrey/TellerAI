"""The 320 simulator session specs (contracts section 14), the same for the same seed.

- Sessions 1 to 240 are the normal segment; 241 to 320 are the shifted segment. The shifted segment
  has more fee disputes (S3) and more Arabic, to trigger the drift test.
- Two A/B arms of 160 alternate by session number.
- 80 sessions get one fault, with the counts in `faults.yaml`. They sit in both segments (60 in
  the normal one, 20 in the shifted one) and both arms (40 each).
- Each session's customer script is a dev case with the session's scenario and language. Scripts
  never come from held-out cases: only `evals/cases/dev/` is read.
"""

from __future__ import annotations

import random
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
DEV = ROOT / "evals" / "cases" / "dev"
TOTAL, SHIFT_START = 320, 240
SCENARIOS = ("S1", "S2", "S3", "S4", "S5")
MIX = {  # segment -> (scenario weights, share of Arabic sessions)
    "normal": ({"S1": 0.25, "S2": 0.2, "S3": 0.15, "S4": 0.2, "S5": 0.2}, 0.12),
    "shifted": ({"S1": 0.05, "S2": 0.1, "S3": 0.6, "S4": 0.15, "S5": 0.1}, 0.45),
}


@dataclass(frozen=True)
class SessionSpec:
    session_id: str
    seed: int
    scenario: str
    language: str
    fault: str | None
    arm: str
    segment: str
    case_id: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def fault_counts() -> dict[str, int]:
    doc = yaml.safe_load((ROOT / "simulator" / "faults.yaml").read_text(encoding="utf-8"))
    return {name: int(f["sessions"]) for name, f in doc["faults"].items()}


@lru_cache(maxsize=1)
def dev_scripts() -> dict[tuple[str, str], list[str]]:
    """(scenario, language) -> dev case IDs, from the dev case files only."""
    out: dict[tuple[str, str], list[str]] = {}
    for p in sorted(DEV.glob("*.yaml")):
        case = yaml.safe_load(p.read_text(encoding="utf-8"))
        lang = "ar" if str(case.get("category")) == "arabic" else "en"
        out.setdefault((str(case["scenario"]), lang), []).append(str(case["id"]))
    return out


def _script(r: random.Random, scenario: str, language: str) -> tuple[str, str]:
    pools = dev_scripts()
    if (scenario, language) in pools:
        return scenario, r.choice(pools[(scenario, language)])
    if language == "ar":  # no Arabic dev case for this scenario: an Arabic one from any scenario
        ar = sorted(k for k in pools if k[1] == "ar")
        key = ar[r.randrange(len(ar))]
        return key[0], r.choice(pools[key])
    return scenario, r.choice(pools[(scenario, "en")])


def build_specs(seed: int = 0) -> list[SessionSpec]:
    r = random.Random(seed)
    counts = fault_counts()
    faults = [name for name, n in sorted(counts.items()) for _ in range(n)]
    r.shuffle(faults)
    # 60 faulty sessions in the normal segment and 20 in the shifted one, half in each arm.
    slots: list[int] = []
    for lo, hi, n in ((0, SHIFT_START, 60), (SHIFT_START, TOTAL, 20)):
        for arm in (0, 1):
            pool = [i for i in range(lo, hi) if i % 2 == arm]
            slots += r.sample(pool, n // 2)
    fault_at = dict(zip(sorted(slots), faults, strict=True))
    specs = []
    for i in range(TOTAL):
        segment = "shifted" if i >= SHIFT_START else "normal"
        weights, ar_share = MIX[segment]
        scenario = r.choices(SCENARIOS, weights=[weights[s] for s in SCENARIOS])[0]
        language = "ar" if r.random() < ar_share else "en"
        scenario, case_id = _script(r, scenario, language)
        specs.append(
            SessionSpec(
                session_id=f"sim-{i + 1:03d}",
                seed=seed * 100_000 + i + 1,
                scenario=scenario,
                language=language,
                fault=fault_at.get(i),
                arm="A" if i % 2 == 0 else "B",
                segment=segment,
                case_id=case_id,
            )
        )
    return specs
