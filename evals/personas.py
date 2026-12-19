"""Simulated persona walkthroughs (HANDOFF "Usability checks"; plan 10 Task 5; decision 175).

`python -m evals.personas <command>`:

- `plan --round round1 [--only persona-task ...]` writes one brief per session to
  build/personas/<round>/<persona>-<task>.md: the biography, the bank identity, the goal, the
  `make browse` commands, and where to write notes. Nothing about how the app works. Round 1 is
  every persona on every task (24 sessions). Round 2 lists only the sessions a fix touched.
- `collect --round round1` joins each session's browse log (build/logs/browse/<session>.jsonl)
  with the persona's notes (results/personas/<round>/notes/<persona>-<task>.json) into
  results/personas/<round>/<persona>-<task>.json, personal data redacted. It fails if a planned
  session is missing.
- `findings` groups round 1's problems by category and place, ranks the groups, and writes
  results/personas/findings.json.
- `fixed --rank N --commit C --after <session file> ...` records a fix and its after sessions.

The persona agents themselves are run by the orchestrator (the paid `personas` row).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "evals" / "personas"
RESULTS = ROOT / "results" / "personas"
BRIEFS = ROOT / "build" / "personas"
LOGS = ROOT / "build" / "logs" / "browse"
SEVERITY = {"blocker": 3, "major": 2, "minor": 1}
NOTE_FIELDS = ("completed", "wrong_turns", "stuck_at", "problems")


def load() -> tuple[dict[str, Any], dict[str, Any]]:
    bios = yaml.safe_load((SPEC / "biographies.yaml").read_text(encoding="utf-8"))
    tasks = yaml.safe_load((SPEC / "tasks.yaml").read_text(encoding="utf-8"))
    return bios, tasks


def session_name(round_: str, persona: str, task: str) -> str:
    return f"{round_}-{persona}-{task}"


def sessions(round_: str, only: list[str] | None = None) -> list[tuple[str, str]]:
    bios, tasks = load()
    pairs = [(p, t) for p in bios["personas"] for t in tasks["tasks"]]
    if only:
        wanted = set(only)
        pairs = [(p, t) for p, t in pairs if f"{p}-{t}" in wanted]
    return pairs


def brief(round_: str, persona: str, task: str) -> str:
    bios, tasks = load()
    p = bios["personas"][persona]
    ident = bios["identities"][p["identity"]]
    s = session_name(round_, persona, task)
    notes = f"results/personas/{round_}/notes/{persona}-{task}.json"
    cats = ", ".join(tasks["categories"])
    return f"""# Your session: {s}

## Who you are
{p["biography"]}

You write in: {p["language"]}.

Your bank details, if the bank asks who you are:
- Name: {ident["name"]}
- Email: {ident["email"]}
- Date of birth: {ident["date_of_birth"]}
- Phone: {ident["phone"]}

## Your goal
{tasks["tasks"][task]["goal"].strip()}

## How you use the bank's website
Only through these commands, one per Bash call, always with S={s}:

    make browse S={s} DO='open /'
    make browse S={s} DO='read'
    make browse S={s} DO='click "<name of a button or link>"'
    make browse S={s} DO='type "<name of a field>" "<your text>"'
    make browse S={s} DO='wait <seconds>'

`read` shows the page as a list of its parts and their names. Start with `open /`.
Stop when your goal is met, or when this person would give up.

## When you stop
Write this JSON, and nothing else, to {notes}:

    {{
      "completed": true or false,
      "wrong_turns": <how many times you did something that didn't help>,
      "stuck_at": "<where you got stuck, in your words>" or null,
      "problems": [
        {{"category": "<one of: {cats}>",
          "where": "<the button, field or message, by its name>",
          "what": "<what went wrong, in one sentence>",
          "severity": "blocker" or "major" or "minor"}}
      ],
      "summary": "<two sentences on how it went>"
    }}
"""


def plan(round_: str, only: list[str] | None = None) -> list[Path]:
    out = []
    folder = BRIEFS / round_
    folder.mkdir(parents=True, exist_ok=True)
    (RESULTS / round_ / "notes").mkdir(parents=True, exist_ok=True)
    for persona, task in sessions(round_, only):
        path = folder / f"{persona}-{task}.md"
        path.write_text(brief(round_, persona, task), encoding="utf-8")
        out.append(path)
    (folder / "plan.json").write_text(
        json.dumps([f"{p}-{t}" for p, t in sessions(round_, only)], indent=1) + "\n", "utf-8"
    )
    return out


def _redact(obj: Any, record: dict[str, Any]) -> Any:
    from teller.guards.redact import redact_obj

    return redact_obj(obj, record)


def read_log(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def session_record(round_: str, persona: str, task: str) -> dict[str, Any]:
    """The session file (contracts section 10) from the browse log and the persona's notes."""
    bios, _ = load()
    notes_path = RESULTS / round_ / "notes" / f"{persona}-{task}.json"
    notes = json.loads(notes_path.read_text(encoding="utf-8")) if notes_path.is_file() else {}
    log = read_log(LOGS / f"{session_name(round_, persona, task)}.jsonl")
    record = bios["identities"][bios["personas"][persona]["identity"]]
    transcript = [
        {"op": e.get("op"), "args": e.get("args", []), "ok": e.get("ok"), "output": e.get("output")}
        for e in log
    ]
    failed = sum(1 for e in log if not e.get("ok"))
    return {
        "persona": persona,
        "task": task,
        "round": round_,
        "completed": bool(notes.get("completed", False)),
        "steps": len(log),
        "wrong_turns": int(notes.get("wrong_turns", failed) or 0),
        "stuck_at": notes.get("stuck_at"),
        "problems": _redact(notes.get("problems", []), record),
        "summary": _redact(notes.get("summary", ""), record),
        "transcript": _redact(transcript, record),
        "simulated": True,
    }


def collect(round_: str) -> tuple[list[Path], list[str]]:
    planned_file = BRIEFS / round_ / "plan.json"
    planned = (
        json.loads(planned_file.read_text(encoding="utf-8"))
        if planned_file.is_file()
        else [f"{p}-{t}" for p, t in sessions(round_)]
    )
    written, missing = [], []
    for name in planned:
        persona, task = _split(name)
        log = LOGS / f"{session_name(round_, persona, task)}.jsonl"
        notes = RESULTS / round_ / "notes" / f"{persona}-{task}.json"
        if not log.is_file() or not notes.is_file():
            missing.append(name)
            continue
        path = RESULTS / round_ / f"{persona}-{task}.json"
        path.write_text(
            json.dumps(session_record(round_, persona, task), indent=1, ensure_ascii=False) + "\n",
            "utf-8",
        )
        written.append(path)
    return written, missing


def _split(name: str) -> tuple[str, str]:
    bios, tasks = load()
    for t in tasks["tasks"]:
        if name.endswith(f"-{t}"):
            p = name[: -len(t) - 1]
            if p in bios["personas"]:
                return p, t
    raise ValueError(f"not a persona-task session name: {name}")


def _place(where: str) -> str:
    return re.sub(r"[^a-z0-9؀-ۿ]+", " ", (where or "").lower()).strip()


def group(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Problems grouped by category and place; ranked by how many sessions hit them, then by the
    worst severity, then by name (so the order is stable)."""
    groups: dict[tuple[str, str], dict[str, Any]] = {}
    hits: dict[tuple[str, str], set[str]] = defaultdict(set)
    for r in records:
        session = f"{r['round']}/{r['persona']}-{r['task']}.json"
        for p in r.get("problems") or []:
            key = (str(p.get("category") or "other"), _place(str(p.get("where") or "")))
            g = groups.setdefault(
                key,
                {"category": key[0], "where": key[1], "what": [], "severity": "minor"},
            )
            if p.get("what") and p["what"] not in g["what"]:
                g["what"].append(p["what"])
            if SEVERITY.get(str(p.get("severity")), 0) > SEVERITY[g["severity"]]:
                g["severity"] = str(p["severity"])
            hits[key].add(session)
    ordered = sorted(
        groups,
        key=lambda k: (-len(hits[k]), -SEVERITY[groups[k]["severity"]], k),
    )
    out = []
    for rank, k in enumerate(ordered, 1):
        g = groups[k]
        out.append(
            {
                "rank": rank,
                **g,
                "sessions": sorted(hits[k]),
                "personas": sorted({s.split("/")[1].rsplit("-", 1)[0] for s in hits[k]}),
                "fixed_in": None,
                "before": sorted(hits[k]),
                "after": [],
            }
        )
    return out


def findings(round_: str = "round1") -> dict[str, Any]:
    folder = RESULTS / round_
    records = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.json"))]
    data = {
        "round": round_,
        "sessions": len(records),
        "completed": sum(1 for r in records if r.get("completed")),
        "groups": group(records),
        "method": "simulated walkthroughs by persona agents; no satisfaction score",
    }
    out = RESULTS / "findings.json"
    old = json.loads(out.read_text(encoding="utf-8")) if out.is_file() else {}
    fixed = {(g["category"], g["where"]): g for g in old.get("groups", []) if g.get("fixed_in")}
    for g in data["groups"]:
        prev = fixed.get((g["category"], g["where"]))
        if prev:
            g["fixed_in"], g["after"] = prev["fixed_in"], prev["after"]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", "utf-8")
    return data


def mark_fixed(rank: int, commit: str, after: list[str]) -> dict[str, Any]:
    path = RESULTS / "findings.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    g = next((g for g in data["groups"] if g["rank"] == rank), None)
    if g is None:
        raise SystemExit(f"no finding ranked {rank}")
    for a in after:
        if not (RESULTS / a).is_file():
            raise SystemExit(f"no session file results/personas/{a}")
    g["fixed_in"], g["after"] = commit, sorted(after)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", "utf-8")
    return g


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m evals.personas")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--round", required=True)
    p.add_argument("--only", nargs="*")
    c = sub.add_parser("collect")
    c.add_argument("--round", required=True)
    sub.add_parser("findings")
    f = sub.add_parser("fixed")
    f.add_argument("--rank", type=int, required=True)
    f.add_argument("--commit", required=True)
    f.add_argument("--after", nargs="+", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "plan":
        paths = plan(a.round, a.only)
        print(f"personas: {len(paths)} briefs in build/personas/{a.round}/")
        return 0
    if a.cmd == "collect":
        written, missing = collect(a.round)
        print(f"personas: {len(written)} session files in results/personas/{a.round}/")
        if missing:
            print(f"personas: missing log or notes for: {', '.join(missing)}", file=sys.stderr)
            return 1
        return 0
    if a.cmd == "findings":
        d = findings()
        print(f"personas: {len(d['groups'])} grouped problems from {d['sessions']} sessions")
        return 0
    g = mark_fixed(a.rank, a.commit, a.after)
    print(f"personas: rank {g['rank']} ({g['category']}: {g['where']}) fixed in {g['fixed_in']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
