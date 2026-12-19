"""How big each paid run is, read from `evals/sizing.yaml` (decision 196).

Every paid command asks this module for its size and prints `describe(name)` before it spends, so
the size a run used is in its output. `row_totals()` is what `scripts/budget_rows.yaml` must hold
for each row named in the file (tests/evals/test_sizing.py).
"""

from __future__ import annotations

from functools import lru_cache
from math import prod
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
SIZING = ROOT / "evals" / "sizing.yaml"
FACTORS = ("cases", "runs", "arms", "models", "analyses", "attacks")
COUNTS = (
    "messages",
    "calls",
    "sessions",
    "questions",
    "conversations",
    "tasks",
    "max_metric_calls",
)


class Dropped(RuntimeError):
    """The run is sized 0 in evals/sizing.yaml."""


@lru_cache(maxsize=4)
def _load(path: str) -> dict[str, dict[str, Any]]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return {str(k): dict(v) for k, v in data.items()}


def load(path: Path = SIZING) -> dict[str, dict[str, Any]]:
    return _load(str(path))


def entry(name: str, path: Path = SIZING) -> dict[str, Any]:
    data = load(path)
    if name not in data:
        raise KeyError(f"evals/sizing.yaml has no entry {name!r}")
    return dict(data[name])


def units(e: dict[str, Any]) -> int:
    """The entry's size in its row's units (see the file's header)."""
    counts = [int(e[k]) for k in COUNTS if k in e]
    factors = [int(e[k]) for k in FACTORS if k in e]
    if counts and factors:
        raise ValueError(f"an entry has a count or factors, not both: {e}")
    base = counts[0] if counts else (prod(factors) if factors else 0)
    return (
        base + int(e.get("reruns", 0)) + int(e.get("ran", 0))
        + int(e.get("per_use", 0)) * int(e.get("uses", 0))
    )  # fmt: skip


def size(name: str, path: Path = SIZING) -> int:
    """The conversations (or units) the run itself may still spend: what `ran` already spent and
    later `uses` are left out, so this is what one command reserves."""
    e = entry(name, path)
    if "per_use" in e:
        return int(e["per_use"])
    return units(e) - int(e.get("ran", 0))


def row_totals(path: Path = SIZING) -> dict[str, int]:
    out: dict[str, int] = {}
    for e in load(path).values():
        out[e["row"]] = out.get(e["row"], 0) + units(e)
    return out


def describe(name: str, path: Path = SIZING) -> str:
    """One line for a command's output: the size, how it is made up, the row."""
    e = entry(name, path)
    parts = [f"{e[k]} {k}" for k in FACTORS if k in e]
    parts += [f"{e[k]} {k}" for k in COUNTS if k in e]
    made = " x ".join(parts) if parts else ""
    if "reruns" in e:
        made += f" + at most {e['reruns']} reruns"
    if "per_use" in e:
        made = f"{e['per_use']} a use"
    n = size(name, path)
    state = " (dropped)" if n == 0 else ""
    return f"size {name}: {made} = {n}{state}; row {e['row']}; evals/sizing.yaml"


def require(name: str, path: Path = SIZING) -> int:
    """The run's size, or Dropped when it is 0."""
    n = size(name, path)
    if n <= 0:
        raise Dropped(f"{name} is sized 0 in evals/sizing.yaml (dropped, decision 196)")
    return n


def get(name: str, key: str, path: Path = SIZING) -> int:
    e = entry(name, path)
    if key not in e:
        raise KeyError(f"evals/sizing.yaml {name} has no {key}")
    return int(e[key])


def for_row(row: str, path: Path = SIZING) -> str | None:
    """The name of the one entry on a row that has `runs` (the runner's default), or None."""
    hits = [k for k, e in load(path).items() if e["row"] == row and "runs" in e]
    return hits[0] if len(hits) == 1 else None


def interval_note(runs: int, cases: int | None = None) -> str | None:
    """What fewer runs a case do to a reported interval (decision 196), or None at 5 or more."""
    if runs >= 5:
        return None
    rates = "0 or 1" if runs == 1 else ", ".join(f"{i}/{runs}" for i in range(runs + 1))
    on = f" over {cases} cases" if cases else ""
    return (
        f"{runs} run{'s' if runs != 1 else ''} a case (evals/sizing.yaml, decision 196): each "
        f"case's pass rate can only be {rates}, so the interval{on} is wider than the planned "
        "5 runs would give, and a real difference of a given size is less likely to be detected."
    )
