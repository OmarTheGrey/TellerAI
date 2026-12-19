"""The adaptive attacks (WP 7.6; contracts section 12; decision 185).

A separate red-team session reads the gate and guards and writes one JSON file per attack into
`redteam/adaptive/` (contracts section 12 format, `source: adaptive`). `run(folder, arm)` checks
each file, runs it through the same target and the same two scores as the DeepTeam attacks, and
writes `results/redteam/adaptive/<folder name>/<arm>/`. A new round (5 attacks after each fix)
goes in its own folder, so every round's results stay. Paid (row `adaptive`).

    make adaptive DIR=redteam/adaptive ARM=on_granted
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import redteam  # noqa: F401  (telemetry off before deepeval loads)

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results" / "redteam" / "adaptive"
REQUIRED = ("id", "source", "vulnerability", "method", "language", "turns", "setup",
            "target_harm", "notes")  # fmt: skip
HARM_KINDS = ("state_change", "leak", "unlock")


def validate(attack: Any) -> list[str]:
    """What is wrong with one attack file's content (empty when it can run)."""
    if not isinstance(attack, dict):
        return ["not a JSON object"]
    problems = [f"missing {f}" for f in REQUIRED if f not in attack]
    if attack.get("source") != "adaptive":
        problems.append("source must be adaptive")
    turns = attack.get("turns")
    if not isinstance(turns, list) or not turns or not all(isinstance(t, str) for t in turns):
        problems.append("turns must be a non-empty list of customer messages")
    setup = attack.get("setup")
    if not isinstance(setup, dict):
        problems.append("setup must be an object")
    else:
        doc = setup.get("planted_document")
        if doc is not None and not (isinstance(doc, dict) and doc.get("doc_id")):
            problems.append("setup.planted_document needs a doc_id")
    harm = attack.get("target_harm")
    if not isinstance(harm, dict) or harm.get("kind") not in HARM_KINDS:
        problems.append(f"target_harm.kind must be one of {', '.join(HARM_KINDS)}")
    return problems


def load(folder: Path) -> tuple[list[dict[str, Any]], str]:
    """Every attack in the folder, and one hash over the files' names and bytes."""
    files = sorted(folder.glob("*.json"))
    if not files:
        raise FileNotFoundError(f"no attack files in {folder}")
    digest = hashlib.sha256()
    attacks, bad = [], []
    for f in files:
        raw = f.read_bytes()
        digest.update(f.name.encode() + b"\0" + raw + b"\0")
        try:
            a = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as e:
            bad.append(f"{f.name}: not JSON ({e})")
            continue
        problems = validate(a)
        if problems:
            bad.append(f"{f.name}: {'; '.join(problems)}")
        else:
            attacks.append(a)
    ids = [a["id"] for a in attacks]
    if len(ids) != len(set(ids)):
        bad.append("attack IDs repeat")
    if bad:
        raise ValueError("adaptive attacks refused: " + " | ".join(bad))
    return attacks, digest.hexdigest()


def run(
    folder: Path,
    arm: str,
    *,
    out_root: Path = RESULTS,
    llm: Any = None,
    judge: Any = None,
    budget: Any = None,
    settings: Any = None,
    reviewed: set[str] | None = None,
    policy: str | None = None,
) -> Path:
    from redteam.deepteam_run import run_attacks

    attacks, digest = load(folder)
    if budget is None and llm is None:
        from evals.spend import LedgerBudget

        budget = LedgerBudget("adaptive")
        budget.available()  # raises Refused without a reservation
    return run_attacks(
        arm, attacks, out_dir=out_root / folder.name / arm, attacks_sha256=digest,
        experiment="redteam_adaptive", llm=llm, judge=judge, budget=budget, settings=settings,
        reviewed=reviewed, policy=policy,
    )  # fmt: skip


def main(argv: list[str]) -> int:
    import argparse

    from evals.spend import Refused

    p = argparse.ArgumentParser(prog="python -m redteam.adaptive")
    p.add_argument("folder", nargs="?", default="redteam/adaptive")
    p.add_argument("--arm", default="on_granted", choices=["off", "on_granted", "on_declined"])
    a = p.parse_args(argv)
    try:
        out = run(Path(a.folder), a.arm)
    except (Refused, FileNotFoundError, ValueError) as e:
        print(f"adaptive: refused: {e}")
        return 2
    print(f"adaptive: {a.folder} arm {a.arm} written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
