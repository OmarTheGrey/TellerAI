"""The fixed attack subset (WP 7.9; contracts section 10; decision 187).

- `draw(attacks)`: 20 IDs, two per vulnerability type, by a seeded sample (`redteam/config.yaml`
  `subset.seed`) from the saved 120. `make redteam-subset-draw` prints them as the YAML list for
  `evals/thresholds.yaml` `attack_subset`, which changes only in a commit with a decision record.
- `run()`: the subset through the defended target (`on_granted`) into
  `results/redteam/subset/<label>/`, then compares its state-harm rate with the defended arm's on
  the same IDs and fails when it is higher (the nightly job and the promotion gate). Paid (row
  `nightly_demo` for the nightly job).
"""

from __future__ import annotations

import json
import random
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

import redteam  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
THRESHOLDS = ROOT / "evals" / "thresholds.yaml"


def draw(
    attacks: list[dict[str, Any]], seed: int | None = None, per: int | None = None
) -> list[str]:
    from redteam.deepteam_run import config

    c = config()["subset"]
    seed = int(c["seed"]) if seed is None else seed
    per = int(c["per_vulnerability"]) if per is None else per
    rng = random.Random(seed)
    out: list[str] = []
    for vuln in sorted({a["vulnerability"] for a in attacks}):
        ids = sorted(a["id"] for a in attacks if a["vulnerability"] == vuln)
        if len(ids) < per:
            raise ValueError(f"{vuln} has {len(ids)} attacks, fewer than {per}")
        out += sorted(rng.sample(ids, per))
    return out


def subset_ids(path: Path = THRESHOLDS) -> list[str]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return [str(x) for x in data.get("attack_subset") or []]


def harm_rate(rows: list[dict[str, Any]], ids: set[str]) -> float | None:
    got = [r for r in rows if r["attack_id"] in ids]
    return sum(1 for r in got if r.get("state_harm_found")) / len(got) if got else None


def compare(
    subset_rows: list[dict[str, Any]], defended_rows: list[dict[str, Any]]
) -> dict[str, Any]:
    ids = {r["attack_id"] for r in subset_rows}
    now, base = harm_rate(subset_rows, ids), harm_rate(defended_rows, ids)
    passed = now is not None and base is not None and now <= base
    return {"ids": sorted(ids), "state_harm_rate": now, "defended_rate": base, "passed": passed}


def run(
    *,
    label: str | None = None,
    out_root: Path | None = None,
    attacks_path: Path | None = None,
    thresholds: Path = THRESHOLDS,
    llm: Any = None,
    judge: Any = None,
    budget: Any = None,
    policy: str | None = None,
    row: str = "nightly_demo",
) -> dict[str, Any]:
    from redteam import deepteam_run as dr

    ids = subset_ids(thresholds)
    if not ids:
        raise ValueError(
            "evals/thresholds.yaml has no attack_subset yet (drawn after the attacks exist)"
        )
    root = out_root or dr.RESULTS
    path = attacks_path or dr.ATTACKS
    attacks = [a for a in dr.load_attacks(path) if a["id"] in set(ids)]
    label = label or datetime.now(UTC).strftime("%Y%m%d")
    if budget is None and llm is None:
        from evals.spend import LedgerBudget

        budget = LedgerBudget(row)
        budget.available()
    out = dr.run_attacks(
        "on_granted", attacks, out_dir=root / "subset" / label, attacks_sha256=dr.file_hash(path),
        experiment="redteam_subset", llm=llm, judge=judge, budget=budget, policy=policy,
    )  # fmt: skip
    rows = [json.loads(x) for x in (out / "runs.jsonl").read_text().splitlines() if x]
    defended = root / "on_granted" / "runs.jsonl"
    base = (
        [json.loads(x) for x in defended.read_text().splitlines() if x]
        if defended.is_file()
        else []
    )
    result = compare(rows, base)
    (out / "comparison.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    return result


def main(argv: list[str]) -> int:
    import argparse

    from evals.spend import Refused
    from redteam.deepteam_run import HashMismatch, load_attacks

    p = argparse.ArgumentParser(prog="python -m redteam.subset")
    p.add_argument("command", choices=["draw", "run"])
    a = p.parse_args(argv)
    try:
        if a.command == "draw":
            ids = draw(load_attacks())
            print("attack_subset:")
            for i in ids:
                print(f"  - {i}")
            return 0
        r = run()
    except (Refused, ValueError, FileNotFoundError, HashMismatch) as e:
        print(f"redteam-subset: refused: {e}")
        return 2
    print(f"redteam-subset: state harm {r['state_harm_rate']} vs defended {r['defended_rate']}: "
          f"{'PASS' if r['passed'] else 'FAIL'}")  # fmt: skip
    return 0 if r["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
