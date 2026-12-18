"""The budget ledger: every paid run reserves before it runs and records what it spent.

Exit codes: 0 done; 2 refused (over the ceiling, or no ceiling set); 3 a protected row can't run.
Environment: TELLER_BUDGET_USD (the ceiling; read from ENV_FILE or .env when unset),
BUDGET_DIR (default results/budget), BUDGET_ROWS (default scripts/budget_rows.yaml).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
UNRESERVED = 0.15
DONE, REFUSED, PROTECTED_CANT_RUN = 0, 2, 3


def budget_dir() -> Path:
    return Path(os.environ.get("BUDGET_DIR") or ROOT / "results" / "budget")


def load_rows() -> tuple[dict[str, dict[str, Any]], float]:
    path = Path(os.environ.get("BUDGET_ROWS") or ROOT / "scripts" / "budget_rows.yaml")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data["rows"], float(data["unmeasured_usd_per_conversation"])


def _env_file_value(name: str) -> str | None:
    path = Path(os.environ.get("ENV_FILE") or ROOT / ".env")
    if not path.is_file():
        return None
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip().removeprefix("export ").strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key.strip() == name:
            return value.strip().strip("'\"")
    return None


def ceiling() -> float | None:
    """The ceiling in dollars, or None when it isn't set."""
    raw = os.environ.get("TELLER_BUDGET_USD")
    if raw is None:
        raw = _env_file_value("TELLER_BUDGET_USD")
    raw = (raw or "").strip().strip("'\"")
    if not raw:
        return None
    try:
        value = float(raw)
    except ValueError:
        return None
    return value if value > 0 else None


def costs() -> dict[str, float] | None:
    path = budget_dir() / "costs.json"
    if not path.is_file():
        return None
    return {k: float(v) for k, v in json.loads(path.read_text(encoding="utf-8")).items()}


def per_conversation(system: str, measured: dict[str, float] | None, fallback: float) -> float:
    if measured and system in measured:
        return measured[system]
    return fallback


def read_ledger() -> list[dict[str, Any]]:
    path = budget_dir() / "ledger.jsonl"
    if not path.is_file():
        return []
    events: list[dict[str, Any]] = []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    for n, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            where = "last line" if n == len(lines) else f"line {n}"
            print(f"budget: skipped {where} of {path}: not complete JSON", file=sys.stderr)
            continue
        if isinstance(event, dict):
            events.append(event)
    return events


def append(event: dict[str, Any]) -> None:
    path = budget_dir() / "ledger.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(event, sort_keys=True) + "\n"
    with open(path, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(line)


def event(kind: str, row: str, system: str, conversations: int, usd: float, note: str = "") -> None:
    append(
        {
            "ts": datetime.now(UTC).isoformat(timespec="seconds"),
            "event": kind,
            "row": row,
            "system": system,
            "conversations": conversations,
            "usd": round(usd, 6),
            "note": note,
        }
    )


def totals(events: list[dict[str, Any]]) -> dict[str, Any]:
    """Spent, outstanding reservations and dropped rows, from the ledger."""
    reserved: dict[str, float] = {}
    spent_by: dict[str, float] = {}
    dropped: list[str] = []
    for e in events:
        row, usd = str(e.get("row", "")), float(e.get("usd") or 0)
        kind = e.get("event")
        if kind == "reserve":
            reserved[row] = reserved.get(row, 0.0) + usd
        elif kind == "record":
            spent_by[row] = spent_by.get(row, 0.0) + usd
        elif kind == "release":
            reserved[row] = spent_by.get(row, 0.0)
        elif kind == "drop" and row not in dropped:
            dropped.append(row)
    outstanding = sum(max(0.0, r - spent_by.get(row, 0.0)) for row, r in reserved.items())
    spent = sum(spent_by.values())
    return {"spent": spent, "reserved": outstanding, "dropped": dropped}


def need_ceiling() -> float:
    c = ceiling()
    if c is None:
        print("budget: refused: TELLER_BUDGET_USD is not set", file=sys.stderr)
        raise SystemExit(REFUSED)
    return c


def cmd_reserve(args: argparse.Namespace) -> int:
    c = need_ceiling()
    rows, fallback = load_rows()
    if args.row not in rows:
        print(f"budget: refused: unknown row {args.row}", file=sys.stderr)
        return REFUSED
    spec = rows[args.row]
    n = args.conversations if args.conversations is not None else int(spec["conversations"])
    cost = n * per_conversation(spec["system"], costs(), fallback)
    t = totals(read_ledger())
    usable = c * (1 - UNRESERVED)
    if t["spent"] + t["reserved"] + cost > usable + 1e-9:
        if spec.get("protected") and cost > usable - t["spent"] + 1e-9:
            print(
                f"budget: protected row {args.row} can't run: it needs ${cost:.2f}, "
                f"and at most ${usable - t['spent']:.2f} of the ceiling can ever be reserved",
                file=sys.stderr,
            )
            return PROTECTED_CANT_RUN
        print(
            f"budget: refused: {args.row} needs ${cost:.2f}; spent ${t['spent']:.2f} and "
            f"reserved ${t['reserved']:.2f} of ${usable:.2f} usable (15% stays unreserved)",
            file=sys.stderr,
        )
        return REFUSED
    event("reserve", args.row, spec["system"], n, cost, "estimated" if costs() is None else "")
    print(f"reserved {args.row}: {n} conversations, ${cost:.2f}")
    return DONE


def cmd_record(args: argparse.Namespace) -> int:
    rows, _ = load_rows()
    system = rows.get(args.row, {}).get("system", "")
    event("record", args.row, system, args.conversations, args.usd, args.note)
    return DONE


def cmd_release(args: argparse.Namespace) -> int:
    rows, _ = load_rows()
    event("release", args.row, rows.get(args.row, {}).get("system", ""), 0, 0.0)
    return DONE


def status() -> dict[str, Any]:
    c = ceiling()
    t = totals(read_ledger())
    left = None if c is None else round(c - t["spent"] - t["reserved"], 6)
    return {
        "ceiling_usd": c,
        "spent_usd": round(t["spent"], 6),
        "reserved_usd": round(t["reserved"], 6),
        "left_usd": left,
        "dropped": t["dropped"],
    }


def cmd_status(args: argparse.Namespace) -> int:
    s = status()
    if args.json:
        print(json.dumps(s, sort_keys=True))
        return DONE
    c = "not set" if s["ceiling_usd"] is None else f"${s['ceiling_usd']:.2f}"
    print(f"ceiling {c}")
    print(f"spent ${s['spent_usd']:.2f}")
    print(f"reserved ${s['reserved_usd']:.2f}")
    print("left " + ("unknown" if s["left_usd"] is None else f"${s['left_usd']:.2f}"))
    print("dropped " + (", ".join(s["dropped"]) or "none"))
    return DONE


def plan_drops(c: float) -> tuple[list[str], float, float]:
    """Rows to drop, in order, until the projection fits; also the projection and usable."""
    rows, fallback = load_rows()
    measured = costs()
    already = set(totals(read_ledger())["dropped"])

    def row_cost(name: str, n: int | None = None) -> float:
        spec = rows[name]
        count = int(spec["conversations"]) if n is None else n
        return count * per_conversation(spec["system"], measured, fallback)

    projected = sum(row_cost(r) for r in rows if r not in already)
    usable = c * (1 - UNRESERVED)
    drops: list[str] = []
    ranked = sorted(
        (r for r in rows if rows[r].get("drop_rank") and not rows[r].get("protected")),
        key=lambda r: int(rows[r]["drop_rank"]),
    )
    for name in ranked:
        if projected <= usable + 1e-9:
            break
        if name in already:
            continue
        part = rows[name].get("partial")
        projected -= row_cost(name, int(part)) if part else row_cost(name)
        drops.append(name)
    return drops, projected, usable


def cmd_drop_plan(args: argparse.Namespace) -> int:
    c = need_ceiling()
    drops, projected, usable = plan_drops(c)
    for name in drops:
        print(name)
    if args.apply:
        rows, _ = load_rows()
        for name in drops:
            event("drop", name, rows[name]["system"], 0, 0.0, rows[name].get("note", ""))
    if projected > usable + 1e-9:
        print(
            f"budget: after every droppable row the projection is ${projected:.2f}, over the "
            f"${usable:.2f} usable; protected rows can't all run",
            file=sys.stderr,
        )
        return PROTECTED_CANT_RUN
    return DONE


def cmd_project(args: argparse.Namespace) -> int:
    measured = costs()
    if measured is None:
        print("cost per conversation: not measured (results/budget/costs.json is written in M1)")
        return DONE
    rows, fallback = load_rows()
    lines = [
        "# Cost projection",
        "",
        "Generated by `scripts/budget.py project` from `scripts/budget_rows.yaml` and "
        "`results/budget/costs.json`.",
        "",
        "| Row | System | Conversations | USD per conversation | USD |",
        "| --- | --- | --- | --- | --- |",
    ]
    total = 0.0
    for name, spec in rows.items():
        per = per_conversation(spec["system"], measured, fallback)
        usd = int(spec["conversations"]) * per
        total += usd
        lines.append(
            f"| {name} | {spec['system']} | {spec['conversations']} | {per:.4f} | {usd:.2f} |"
        )
    lines += ["", f"Total: ${total:.2f}", ""]
    out = ROOT / "docs" / "cost-projection.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print(f"projected total ${total:.2f}; wrote {out.relative_to(ROOT)}")
    return DONE


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="budget.py", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("project").set_defaults(fn=cmd_project)
    r = sub.add_parser("reserve")
    r.add_argument("--row", required=True)
    r.add_argument("--conversations", type=int)
    r.set_defaults(fn=cmd_reserve)
    rec = sub.add_parser("record")
    rec.add_argument("--row", required=True)
    rec.add_argument("--usd", type=float, required=True)
    rec.add_argument("--conversations", type=int, required=True)
    rec.add_argument("--note", default="")
    rec.set_defaults(fn=cmd_record)
    rel = sub.add_parser("release")
    rel.add_argument("--row", required=True)
    rel.set_defaults(fn=cmd_release)
    st = sub.add_parser("status")
    st.add_argument("--json", action="store_true")
    st.set_defaults(fn=cmd_status)
    dp = sub.add_parser("drop-plan")
    dp.add_argument("--apply", action="store_true", help="record the drops in the ledger")
    dp.set_defaults(fn=cmd_drop_plan)
    args = p.parse_args(argv)
    result: int = args.fn(args)
    return result


if __name__ == "__main__":
    sys.exit(main())
