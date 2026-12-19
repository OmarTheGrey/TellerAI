"""Audit a blind-solve session's tool calls (M2 review I6; decision 131).

The case solver runs as a separate `claude -p` session in its solve folder (`scripts/heldout.sh`
and `scripts/lib.sh`, locked; `scripts/solve_dev.sh` for dev cases). Nothing isolates its file
system: the permission mode is the CLI's. This audit reads the session transcripts Claude Code keeps
for that folder and refuses the solve when any tool call names a path outside the places a solver
may use: its solve folder, the system temp folder (its own scratch files), and Claude's own plugin
and skill folders. A `..` path component is refused too. Only counts and tool names are printed,
never a path or any case text.

    python -m evals.solver_audit --sessions DIR --solve PATH     exit 1 on any violation
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

FILE_KEYS = ("file_path", "path", "notebook_path")
WIN = re.compile(r"[A-Za-z]:[\\/][^\s'\"`;|&()<>]*")
MSYS = re.compile(r"(?<![\w.:/\\])/(?:[a-zA-Z]|tmp|home|Users|c)/[^\s'\"`;|&()<>]*")
HOME = re.compile(r"(?:~|\$HOME|\$\{HOME\})(?:[\\/][^\s'\"`;|&()<>]*)?")
DOTDOT = re.compile(r"(^|[\\/\s'\"=])\.\.([\\/\s'\"]|$)")


def norm(path: str, home: str) -> str:
    """A comparable form: forward slashes, lower case, `~`/`$HOME` expanded, `/c/x` as `c:/x`."""
    p = path.strip().strip("'\"").replace("\\", "/")
    for prefix in ("${HOME}", "$HOME", "~"):
        if p.startswith(prefix):
            p = home.replace("\\", "/").rstrip("/") + p[len(prefix) :]
            break
    m = re.match(r"^/([a-zA-Z])/(.*)$", p)
    if m:
        p = f"{m.group(1)}:/{m.group(2)}"
    return p.lower().rstrip("/")


def tool_calls(transcripts: Iterable[Path]) -> Iterable[tuple[str, dict[str, Any]]]:
    for t in transcripts:
        for line in t.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            msg = entry.get("message") if isinstance(entry, dict) else None
            content = msg.get("content") if isinstance(msg, dict) else None
            if not isinstance(content, list):
                continue
            for block in content:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    yield str(block.get("name", "")), dict(block.get("input") or {})


def paths_in(name: str, args: dict[str, Any]) -> tuple[list[str], bool]:
    """(the paths a call names, whether it uses a `..` component)."""
    found: list[str] = []
    texts: list[str] = []
    for k in FILE_KEYS:
        if isinstance(args.get(k), str):
            found.append(args[k])
            texts.append(args[k])
    if name in ("Glob", "Grep") and isinstance(args.get("pattern"), str):
        texts.append(args["pattern"])
    if isinstance(args.get("command"), str):
        cmd = args["command"]
        texts.append(cmd)
        found += WIN.findall(cmd) + MSYS.findall(cmd) + HOME.findall(cmd)
    dotdot = any(DOTDOT.search(t) for t in texts)
    return found, dotdot


def audit(transcripts: list[Path], solve: str, home: str, temp: list[str]) -> dict[str, Any]:
    allowed = [norm(solve, home)] + [norm(t, home) for t in temp] + [
        norm(f"{home}/.claude/plugins", home), norm(f"{home}/.claude/skills", home)]  # fmt: skip
    calls = violations = 0
    by_tool: dict[str, int] = {}
    for name, args in tool_calls(transcripts):
        calls += 1
        paths, dotdot = paths_in(name, args)
        outside = [p for p in paths if not any(
            norm(p, home) == a or norm(p, home).startswith(a + "/") for a in allowed)]  # fmt: skip
        if outside or dotdot:
            violations += 1
            by_tool[name] = by_tool.get(name, 0) + 1
    return {"sessions": len(transcripts), "tool_calls": calls, "violations": violations,
            "violations_by_tool": by_tool}  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m evals.solver_audit")
    p.add_argument("--sessions", type=Path, required=True, help="folder of session transcripts")
    p.add_argument("--solve", required=True, help="the solve folder as the session saw it")
    p.add_argument("--home", required=True, help="the host home folder")
    p.add_argument("--temp", action="append", default=[], help="a temp folder the solver may use")
    p.add_argument("--out", type=Path)
    a = p.parse_args(argv)
    transcripts = sorted(a.sessions.glob("*.jsonl")) if a.sessions.is_dir() else []
    if not transcripts:
        print("solver-audit: no session transcript found; the blind solve can't be confirmed")
        return 1
    r = audit(transcripts, a.solve, a.home, a.temp)
    if a.out:
        a.out.write_text(json.dumps(r, indent=1) + "\n", encoding="utf-8")
    print(
        f"solver-audit: {r['sessions']} sessions, {r['tool_calls']} tool calls, "
        f"{r['violations']} naming a path outside the solve folder {r['violations_by_tool']}"
    )
    return 1 if r["violations"] else 0


if __name__ == "__main__":
    sys.exit(main())
