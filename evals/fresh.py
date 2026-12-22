"""The fresh test set (decision 216): cases written after prompt v009 was final, to measure it on
requests nobody tuned on. The held-out cases were run once, with v007, and are not run again.

    make fresh-check ROUNDS="build/logs/fresh/a1 build/logs/fresh/a2"

Each round folder holds `kit/cases/` (the author's cases, from `make author-kit`) and
`solve/solutions/` (a separate blind solve, from `make solver-kit`). A case is kept only if it
passes the rules the held-out set had to pass: its format, silence fails, it replays the same
twice, its changes cite policy, the blind solve reaches the same state with the same required
calls, and it is no near-copy of a dev case. Kept cases go to `evals/fresh/cases/`, with their
hashes and every rejection in `evals/fresh/manifest.json`, which is committed before the run.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from evals.schema import Case, CaseFormatError, load_case
from evals.validate import RuleFailure, load_solution, near_copies, validate_case

ROOT = Path(__file__).resolve().parents[1]
FRESH = ROOT / "evals" / "fresh"


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def fresh_cases(folder: Path = FRESH) -> list[Case]:
    """The kept cases. Refuses a file that isn't the one the manifest froze."""
    listed = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))["cases"]
    out = []
    for cid, sha in sorted(listed.items()):
        p = folder / "cases" / f"{cid}.yaml"
        if _sha(p) != sha:
            raise ValueError(f"{cid}: the file changed after it was frozen")
        out.append(load_case(p))
    return out


def check(rounds: list[Path], out: Path = FRESH) -> dict[str, Any]:
    if (out / "manifest.json").exists():
        raise SystemExit("fresh-check: the fresh set is already frozen; it isn't changed")
    dev = [load_case(p) for p in sorted((ROOT / "evals" / "cases" / "dev").glob("*.yaml"))]
    seen = {c.id for c in dev}
    kept: dict[str, Path] = {}
    rejected: dict[str, list[str]] = {}
    cases: list[Case] = []
    for r in rounds:
        for p in sorted((r / "kit" / "cases").glob("*.yaml")):
            try:
                case = load_case(p)
            except CaseFormatError as e:
                rejected[p.stem] = [f"rule 0: {e}"]
                continue
            solution = load_solution(case.id, r / "solve" / "solutions")
            failures = list(validate_case(case, solution if solution is not None else []))
            if solution is None:
                failures.append(RuleFailure(4, "no blind solve"))
            if case.id in seen or near_copies(dev, [case]):
                failures.append(RuleFailure(5, "near-copy of a dev case"))
            if failures:
                rejected[case.id] = [str(f) for f in failures]
                continue
            seen.add(case.id)
            kept[case.id] = p
            cases.append(case)
    (out / "cases").mkdir(parents=True, exist_ok=True)
    for cid, p in kept.items():
        shutil.copyfile(p, out / "cases" / f"{cid}.yaml")
    manifest = {
        "authored": len(kept) + len(rejected),
        "kept": len(kept),
        "by_scenario": dict(sorted(Counter(str(c.scenario) for c in cases).items())),
        "by_category": dict(sorted(Counter(str(c.category) for c in cases).items())),
        "cases": {cid: _sha(out / "cases" / f"{cid}.yaml") for cid in sorted(kept)},
        "rejected": rejected,
    }
    (out / "manifest.json").write_text(
        json.dumps(manifest, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    return manifest


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m evals.fresh")
    p.add_argument("rounds", nargs="+", type=Path)
    m = check(p.parse_args(argv).rounds)
    print(f"fresh-check: kept {m['kept']} of {m['authored']}: {m['by_scenario']}")
    for cid, why in m["rejected"].items():
        print(f"  rejected {cid}: {'; '.join(why)[:300]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
