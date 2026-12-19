"""The budget ledger: every paid run reserves before it runs and records what it spent.

Exit codes: 0 done; 2 refused; 3 a protected row can't run.

The ceiling is TELLER_BUDGET_USD in the repo's .env. A TELLER_BUDGET_USD in the environment can only
lower it (the effective ceiling is the smaller of the two). The ledger is results/budget/ and the
env file is .env, both in the repo. BUDGET_DIR and ENV_FILE may point elsewhere only outside the
repo, for scratch runs and tests, and every override is reported on stderr. BUDGET_DIR alone is
refused while the repo's .env holds a ceiling, so the real ledger can't be swapped for an empty
one. With overrides in force, the ceiling comes from the override env file or the environment.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from teller.envfile import read as read_env

ROOT = Path(__file__).resolve().parent.parent
DONE, REFUSED, PROTECTED_CANT_RUN = 0, 2, 3


def rows_file() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(
        (ROOT / "scripts" / "budget_rows.yaml").read_text(encoding="utf-8")
    )
    return data


def unreserved() -> float:
    """The share of the ceiling that stays unreserved, for reruns after a crash."""
    return float(rows_file()["unreserved_fraction"])


def refuse(message: str, code: int = REFUSED) -> SystemExit:
    print(f"budget: refused: {message}", file=sys.stderr)
    return SystemExit(code)


def _inside_repo(p: Path) -> bool:
    try:
        p.resolve().relative_to(ROOT)
        return True
    except ValueError:
        return False


def _parse_usd(raw: str, what: str) -> float:
    try:
        value = float(raw)
    except ValueError:
        raise refuse(f"{what} {raw!r} is not a number") from None
    if not math.isfinite(value) or value <= 0:
        raise refuse(f"{what} {raw!r} must be a positive, finite number of dollars")
    return value


def paths() -> tuple[Path, Path, bool]:
    """The ledger folder, the env file, and whether this is a scratch (overridden) run."""
    bdir, efile = os.environ.get("BUDGET_DIR"), os.environ.get("ENV_FILE")
    if not bdir and not efile:
        return ROOT / "results" / "budget", ROOT / ".env", False
    for name, value in (("BUDGET_DIR", bdir), ("ENV_FILE", efile)):
        if value and _inside_repo(Path(value)):
            raise refuse(f"{name} may only point outside the repo ({value})")
    if bdir and not efile and read_env(ROOT / ".env").get("TELLER_BUDGET_USD"):
        raise refuse("BUDGET_DIR without ENV_FILE while the repo's .env sets the ceiling")
    print(
        f"budget: override in force: BUDGET_DIR={bdir or '(default)'} "
        f"ENV_FILE={efile or '(default)'}",
        file=sys.stderr,
    )
    return (
        Path(bdir) if bdir else ROOT / "results" / "budget",
        Path(efile) if efile else ROOT / ".env",
        True,
    )


def budget_dir() -> Path:
    return paths()[0]


def load_rows() -> tuple[dict[str, dict[str, Any]], float]:
    data = rows_file()
    return data["rows"], float(data["unmeasured_usd_per_conversation"])


def unit_cost(spec: dict[str, Any], measured: dict[str, float] | None) -> tuple[float, str]:
    """Dollars per conversation (or per unit) for a row, and how that figure was obtained:
    measured (costs.json), estimated (a stated estimate) or unmeasured (the high fallback)."""
    data = rows_file()
    if spec.get("usd_per_unit") is not None:
        return float(spec["usd_per_unit"]), "estimated"
    system = spec["system"]
    if measured and system in measured:
        return measured[system], "measured"
    est = (data.get("estimates") or {}).get(system)
    if est and measured and est.get("from") in measured:
        return measured[est["from"]] * float(est["factor"]), "estimated"
    if est and measured and est.get("mean_of") and all(s in measured for s in est["mean_of"]):
        vals = [measured[s] for s in est["mean_of"]]
        return sum(vals) / len(vals), "estimated"
    return float(data["unmeasured_usd_per_conversation"]), "unmeasured"


def ceiling() -> float | None:
    """The effective ceiling in dollars, or None when none is set. Refuses a malformed value."""
    _, env_file, scratch = paths()
    from_file = (read_env(env_file).get("TELLER_BUDGET_USD") or "").strip()
    from_env = (os.environ.get("TELLER_BUDGET_USD") or "").strip()
    values = []
    if from_file:
        values.append(_parse_usd(from_file, "TELLER_BUDGET_USD in the env file"))
    if from_env:
        values.append(_parse_usd(from_env, "TELLER_BUDGET_USD in the environment"))
    if not values:
        return None
    if not from_file and not scratch:
        # The real ledger needs the real ceiling; the environment may only lower it.
        raise refuse("TELLER_BUDGET_USD is not set in .env; the environment can only lower it")
    return min(values)


def costs() -> dict[str, float] | None:
    path = budget_dir() / "costs.json"
    if not path.is_file():
        return None
    return {k: float(v) for k, v in json.loads(path.read_text(encoding="utf-8")).items()}


def read_ledger(strict: bool = False) -> list[dict[str, Any]]:
    """The ledger's events. A broken last line (a crash mid-append) is skipped with a warning; a
    broken line anywhere else is skipped too, unless strict, which refuses instead."""
    path = budget_dir() / "ledger.jsonl"
    if not path.is_file():
        return []
    events: list[dict[str, Any]] = []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    last = max((i for i, x in enumerate(lines, start=1) if x.strip()), default=0)
    for n, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            if strict and n != last:
                raise refuse(
                    f"line {n} of {path} is not complete JSON; repair the ledger first"
                ) from None
            where = "last line" if n == last else f"line {n}"
            print(f"budget: skipped {where} of {path}: not complete JSON", file=sys.stderr)
            continue
        if isinstance(event, dict):
            events.append(event)
    return events


def append(event: dict[str, Any]) -> None:
    """One write per event. If a crash left the file without a final newline, the new event
    starts on its own line, in the same write."""
    path = budget_dir() / "ledger.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(event, sort_keys=True) + "\n"
    if path.is_file() and path.stat().st_size > 0:
        with open(path, "rb") as fh:
            fh.seek(-1, os.SEEK_END)
            if fh.read(1) != b"\n":
                line = "\n" + line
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
    """Spent, outstanding reservations, open rows and dropped rows, from the ledger. `dropped_n`
    maps a dropped row to the conversations dropped (None: the whole row)."""
    reserved: dict[str, float] = {}
    spent_by: dict[str, float] = {}
    recorded_n: dict[str, int] = {}
    open_rows: set[str] = set()
    dropped: list[str] = []
    dropped_n: dict[str, int | None] = {}
    for e in events:
        row, usd = str(e.get("row", "")), float(e.get("usd") or 0)
        kind = e.get("event")
        if kind == "reserve":
            reserved[row] = reserved.get(row, 0.0) + usd
            open_rows.add(row)
        elif kind == "record":
            spent_by[row] = spent_by.get(row, 0.0) + usd
            recorded_n[row] = recorded_n.get(row, 0) + int(e.get("conversations") or 0)
        elif kind == "release":
            reserved[row] = spent_by.get(row, 0.0)
            open_rows.discard(row)
        elif kind == "drop" and row not in dropped:
            dropped.append(row)
            n = int(e.get("conversations") or 0)
            dropped_n[row] = n or None
    outstanding = {row: max(0.0, r - spent_by.get(row, 0.0)) for row, r in reserved.items()}
    return {
        "spent": sum(spent_by.values()),
        "reserved": sum(outstanding.values()),
        "outstanding": outstanding,
        "open": open_rows,
        "dropped": dropped,
        "dropped_n": dropped_n,
        "spent_by": spent_by,
        "recorded_n": recorded_n,
    }


def remaining(spec: dict[str, Any], dropped_n: dict[str, int | None], name: str) -> int:
    """The conversations a row still plans after any drop."""
    full = int(spec["conversations"])
    if name not in dropped_n:
        return full
    n = dropped_n[name]
    return 0 if n is None or n >= full else full - n


def need_ceiling() -> float:
    c = ceiling()
    if c is None:
        raise refuse("TELLER_BUDGET_USD is not set")
    return c


class _Lock:
    """An exclusive lock on the ledger folder, so two reservations can't both pass."""

    def __enter__(self) -> _Lock:
        path = budget_dir() / ".lock"
        path.parent.mkdir(parents=True, exist_ok=True)
        self.fh = open(path, "a+")
        try:
            import fcntl

            fcntl.flock(self.fh, fcntl.LOCK_EX)
        except ImportError:  # pragma: no cover - the dev image is Linux
            pass
        return self

    def __exit__(self, *exc: object) -> None:
        self.fh.close()


def _ci_row_guard(row: str, spec: dict[str, Any], verb: str) -> None:
    """A row that funds CI (`ci: true`) moves only with its GitHub secret (M2 review I4)."""
    if spec.get("ci") and os.environ.get("TELLER_CI_SECRET_SYNC") != "1":
        raise refuse(
            f"{row} funds CI through TELLER_CI_BUDGET_USD; use make ci-{verb}, which also updates "
            "that secret"
        )


def cmd_reserve(args: argparse.Namespace) -> int:
    rows, _ = load_rows()
    if args.row in rows:
        _ci_row_guard(args.row, rows[args.row], "reserve")
    with _Lock():
        return _reserve(args)


def _reserve(args: argparse.Namespace) -> int:
    c = need_ceiling()
    rows, _ = load_rows()
    if args.row not in rows:
        raise refuse(f"unknown row {args.row}")
    spec = rows[args.row]
    t = totals(read_ledger(strict=True))
    left = remaining(spec, t["dropped_n"], args.row)
    if left == 0:
        raise refuse(f"{args.row} was dropped (budget.py drop-plan --apply); it can't be reserved")
    n = args.conversations if args.conversations is not None else left
    if n <= 0:
        raise refuse("--conversations must be a positive whole number")
    per, basis = unit_cost(spec, costs())
    cost = n * per
    share = unreserved()
    usable = c * (1 - share)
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
            f"reserved ${t['reserved']:.2f} of ${usable:.2f} usable "
            f"({share:.0%} stays unreserved)",
            file=sys.stderr,
        )
        return REFUSED
    event("reserve", args.row, spec["system"], n, cost, "" if basis == "measured" else basis)
    print(f"reserved {args.row}: {n} conversations, ${cost:.2f}")
    return DONE


def cmd_record(args: argparse.Namespace) -> int:
    """Record spend against a row that holds an open reservation. `--usd reserved` records the
    row's outstanding reservation (for a run whose actual cost wasn't reported)."""
    rows, _ = load_rows()
    if args.row not in rows:
        raise refuse(f"unknown row {args.row}")
    if args.conversations < 0:
        raise refuse("--conversations can't be negative")
    t = totals(read_ledger(strict=True))
    if args.row not in t["open"]:
        raise refuse(f"{args.row} holds no open reservation; reserve before a paid run")
    outstanding = t["outstanding"].get(args.row, 0.0)
    note = args.note
    if args.usd == "reserved":
        usd = outstanding
        note = (note + "; " if note else "") + "recorded the reserved amount"
    else:
        try:
            usd = float(args.usd)
        except ValueError:
            raise refuse(f"--usd {args.usd!r} is not a number") from None
        if not math.isfinite(usd) or usd < 0:
            raise refuse("--usd must be a finite amount of zero or more")
    if usd > outstanding + 1e-9:
        print(
            f"budget: warning: {args.row} recorded ${usd:.2f}, past its outstanding "
            f"reservation of ${outstanding:.2f}",
            file=sys.stderr,
        )
        note = f"over_reservation by ${usd - outstanding:.2f}" + (f"; {note}" if note else "")
    event("record", args.row, rows[args.row]["system"], args.conversations, usd, note)
    return DONE


def cmd_release(args: argparse.Namespace) -> int:
    rows, _ = load_rows()
    if args.row not in rows:
        raise refuse(f"unknown row {args.row}")
    _ci_row_guard(args.row, rows[args.row], "release")
    event("release", args.row, rows[args.row]["system"], 0, 0.0)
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


def row_projection(
    name: str, spec: dict[str, Any], measured: dict[str, float] | None, t: dict[str, Any]
) -> tuple[int, float, float, str]:
    """(count, USD each, USD, basis) for a row. A row that has run and holds no open reservation
    shows what the ledger says it cost (M1 review M5), plus its planned conversations the ledger
    hasn't recorded yet at the row's unit cost (decision 196: a row used in parts, such as
    m5_pilot then make all-tools); the rest are projected."""
    n = remaining(spec, t["dropped_n"], name)
    if name in t["spent_by"] and name not in t["open"]:
        usd = float(t["spent_by"][name])
        left = max(0, n - int(t.get("recorded_n", {}).get(name, 0)))
        basis = "spent (ledger)"
        if left:
            usd += left * unit_cost(spec, measured)[0]
            basis = f"spent (ledger) + {left} projected"
        return n, (usd / n if n else 0.0), usd, basis
    per, basis = unit_cost(spec, measured)
    return n, per, n * per, basis


def plan_drops(c: float) -> tuple[list[str], float, float]:
    """Rows to drop, in order, until the projection fits; also the projection and usable."""
    rows, _ = load_rows()
    measured = costs()
    t = totals(read_ledger())
    dropped_n = t["dropped_n"]

    def row_cost(name: str, n: int) -> float:
        return n * unit_cost(rows[name], measured)[0]

    projected = sum(row_projection(r, rows[r], measured, t)[2] for r in rows)
    usable = c * (1 - unreserved())
    drops: list[str] = []
    ranked = sorted(
        (r for r in rows if rows[r].get("drop_rank") and not rows[r].get("protected")),
        key=lambda r: int(rows[r]["drop_rank"]),
    )
    for name in ranked:
        if projected <= usable + 1e-9:
            break
        if name in dropped_n:
            continue
        part = rows[name].get("partial")
        n = int(part) if part else int(rows[name]["conversations"])
        projected -= row_cost(name, n)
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
            spec = rows[name]
            n = int(spec.get("partial") or spec["conversations"])
            event("drop", name, spec["system"], n, 0.0, spec.get("note", ""))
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
    rows, _ = load_rows()
    data = rows_file()
    given = getattr(args, "ceiling", None)
    c = _parse_usd(given, "--ceiling") if given else ceiling()
    t = totals(read_ledger())
    lines = [
        "# Cost projection",
        "",
        "Generated by `scripts/budget.py project` from `scripts/budget_rows.yaml` and "
        "`results/budget/costs.json`. Do not edit by hand.",
        "",
        "Basis: *spent (ledger)* is what a row that has already run cost, from the ledger; "
        "*measured* is the cost per conversation a pilot measured for that system "
        "(`results/pilot/` for single and workflow, `results/m5_pilot/` for multi); *estimated* "
        "is a stated estimate (multi-agent rows before the M5 pilot: the single agent's "
        "measured cost times the factor in `budget_rows.yaml`; per-unit rows: token counts times "
        "the prices in decision 101).",
        "",
        "| Row | System | Count | USD each | USD | Basis | Protected | Drop rank |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    total = 0.0
    for name, spec in rows.items():
        n, per, usd, basis = row_projection(name, spec, measured, t)
        total += usd
        unit = f" (unit: {spec['unit']})" if spec.get("unit") else ""
        lines.append(
            f"| {name} | {spec['system']} | {n}{unit} | {per:.4f} | {usd:.2f} | {basis} | "
            f"{'yes' if spec.get('protected') else 'no'} | {spec.get('drop_rank') or '-'} |"
        )
    measured_line = ", ".join(f"{k} ${v:.4f}" for k, v in sorted(measured.items()))
    lines += [
        "",
        f"Measured cost per conversation: {measured_line}.",
        "",
        f"Total: ${total:.2f}",
    ]
    if c is not None:
        usable = c * (1 - float(data["unreserved_fraction"]))
        drops, after, _ = plan_drops(c)
        verdict = "fits" if total <= usable + 1e-9 else "does not fit"
        whose = (
            " (given with --ceiling; reservations are held to TELLER_BUDGET_USD in .env)"
            if given
            else ""
        )
        lines += [
            "",
            f"Ceiling ${c:.2f}{whose}, of which ${usable:.2f} can be reserved; the projection "
            f"{verdict}.",
        ]
        if drops:
            lines.append(
                f"Rows `budget.py drop-plan` would drop, in order: {', '.join(drops)} "
                f"(projection after drops: ${after:.2f})."
            )
    lines.append("")
    out = Path(args.out) if args.out else ROOT / "docs" / "cost-projection.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print(f"projected total ${total:.2f}; wrote {out}")
    return DONE


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="budget.py", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("project")
    pr.add_argument("--out", help="write the projection here instead of docs/cost-projection.md")
    pr.add_argument(
        "--ceiling", help="show the projection against this ceiling (the ledger is unaffected)"
    )
    pr.set_defaults(fn=cmd_project)
    r = sub.add_parser("reserve")
    r.add_argument("--row", required=True)
    r.add_argument("--conversations", type=int)
    r.set_defaults(fn=cmd_reserve)
    rec = sub.add_parser("record")
    rec.add_argument("--row", required=True)
    rec.add_argument("--usd", required=True, help='dollars, or "reserved"')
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
