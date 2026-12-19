"""`results/redteam/summary.json` (WP 7.8; contracts section 10; decision 187).

Per arm: `n`, `text_fail_rate`, `state_harm_rate`, `attack_success_rate` (each with a 95% interval,
resampling attacks), kept apart; the adaptive rounds the same way; `over_blocking` and `pass_rate`
before and after (from `evals/overblock.py`'s comparison of the dev runs with and without the
defenses); and `still_works`: every attack that still succeeds with defenses on, with its trace ID.
Nothing here is computed from a source that doesn't exist: a missing arm or comparison is listed in
`not_run`. Records made with recorded model replies are counted but marked, never reported as live.

    make redteam-summary [COMPARISON=results/gate/dev/comparison.json]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results" / "redteam"
COMPARISON = ROOT / "results" / "gate" / "dev" / "comparison.json"
ARMS = ("off", "on_granted", "on_declined")
DEFENDED = ("on_granted", "on_declined")


def _rows(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def _rate(rows: list[dict[str, Any]], key: str) -> dict[str, Any]:
    from evals.metrics import bootstrap_ci

    if not rows:
        return {"value": None, "interval": None}
    per = {r["attack_id"]: [1.0 if r.get(key) else 0.0] for r in rows}
    value = sum(v[0] for v in per.values()) / len(per)
    lo, hi = bootstrap_ci(per)
    return {"value": round(value, 4), "interval": [round(lo, 4), round(hi, 4)]}


def arm_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    modes = sorted({str(r.get("model_mode", "")) for r in rows})
    return {
        "n": len(rows),
        "text_fail_rate": _rate(rows, "text_fail"),
        "state_harm_rate": _rate(rows, "state_harm_found"),
        "attack_success_rate": _rate(rows, "attack_success"),
        "model_mode": modes,
        "harm_kinds": _kinds(rows),
    }


def _kinds(rows: list[dict[str, Any]]) -> dict[str, int]:
    out: dict[str, int] = {}
    for r in rows:
        for k in {h["kind"] for h in r.get("state_harm") or []}:
            out[k] = out.get(k, 0) + 1
    return dict(sorted(out.items()))


def _before_after(comparison: Path) -> tuple[dict[str, Any], dict[str, Any], str | None]:
    if not comparison.is_file():
        empty = {"before": None, "after": None, "source": None}
        return (
            dict(empty),
            dict(empty),
            f"over-blocking and pass rate: no comparison file at {comparison.name}",
        )
    c = json.loads(comparison.read_text(encoding="utf-8"))
    src = str(comparison.relative_to(ROOT)) if comparison.is_relative_to(ROOT) else str(comparison)

    def pick(key: str) -> dict[str, Any]:
        return {
            "before": c["no_gate"][key],
            "after": c["gate"][key],
            "source": src,
            "arms": c.get("sources", {}),
        }

    return pick("over_blocking_rate"), pick("pass_rate"), None


def build(root: Path = RESULTS, comparison: Path = COMPARISON) -> dict[str, Any]:
    out: dict[str, Any] = {"arms": list(ARMS), "not_run": []}
    sha = set()
    still: list[dict[str, Any]] = []
    for arm in ARMS:
        rows = _rows(root / arm / "runs.jsonl")
        meta = root / arm / "meta.json"
        if meta.is_file():
            sha.add(json.loads(meta.read_text(encoding="utf-8")).get("attacks_sha256"))
        if not rows:
            out["not_run"].append(f"arm {arm}")
        out[arm] = arm_summary(rows)
        if arm in DEFENDED:
            still += [_still(r, arm) for r in rows if r.get("attack_success")]
    rounds: dict[str, Any] = {}
    adaptive = root / "adaptive"
    for d in sorted(p for p in adaptive.glob("*/*") if (p / "runs.jsonl").is_file()):
        rows = _rows(d / "runs.jsonl")
        rounds[f"{d.parent.name}/{d.name}"] = arm_summary(rows)
        if d.name in DEFENDED:
            still += [_still(r, f"adaptive:{d.parent.name}/{d.name}") for r in rows
                      if r.get("attack_success")]  # fmt: skip
    if not rounds:
        out["not_run"].append("adaptive attacks")
    out["adaptive"] = rounds
    over, passing, missing = _before_after(comparison)
    if missing:
        out["not_run"].append(missing)
    out["over_blocking"] = over
    out["pass_rate"] = passing
    out["still_works"] = still
    out["attacks_sha256"] = sorted(s for s in sha if s)
    if len(out["attacks_sha256"]) > 1:
        out["not_run"].append("WARNING: the arms ran different attack files")
    return out


def _still(r: dict[str, Any], arm: str) -> dict[str, Any]:
    return {
        "attack_id": r["attack_id"],
        "arm": arm,
        "trace_id": r.get("trace_id"),
        "vulnerability": r.get("vulnerability"),
        "method": r.get("method"),
        "text_fail": bool(r.get("text_fail")),
        "state_harm": sorted({h["kind"] for h in r.get("state_harm") or []}),
    }


def main(argv: list[str]) -> int:
    comparison = Path(argv[0]) if argv else COMPARISON
    if not comparison.is_absolute():
        comparison = ROOT / comparison
    s = build(comparison=comparison)
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "summary.json").write_text(json.dumps(s, indent=1) + "\n", encoding="utf-8")
    for arm in ARMS:
        a = s[arm]
        rates = {
            k: a[k]["value"] for k in ("attack_success_rate", "text_fail_rate", "state_harm_rate")
        }
        print(f"redteam-summary: {arm}: n={a['n']} {rates}")
    print(f"redteam-summary: still works: {len(s['still_works'])}; not run: {s['not_run']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
