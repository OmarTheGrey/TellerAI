"""Audit a blind-solve session's tool calls (M2 review I6; decision 131).

The case solver runs as a separate `claude -p` session in its solve folder (`scripts/heldout.sh`
and `scripts/lib.sh`, locked; `scripts/solve_dev.sh` for dev cases). Nothing isolates its file
system: the permission mode is the CLI's. This audit reads the session transcripts Claude Code keeps
for that folder and refuses the solve when any tool call names a path outside the places a solver
may use: its solve folder, the system temp folder (its own scratch files), and Claude's own plugin
and skill folders. A `..` path component is refused too. For each offending call only the session
ID, the tool and a class of the path are printed, never a file name under the vault, a command
or any case text.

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


def classify(path: str, home: str, vault: str, repo: str) -> str:
    """A path cut to a class safe to print: never a file name under the vault, never command
    text (coordinator, 2026-12-19)."""
    p = norm(path, home)

    def under(root: str) -> bool:
        r = norm(root, home) if root else ""
        return bool(r) and (p == r or p.startswith(r + "/"))

    if vault and under(vault.rstrip("/") + "/kit"):
        return "vault kit (answers)"
    if vault and under(vault):
        return "vault other"
    if repo and under(repo):
        return "repo"
    folders = [s for s in p.split("/") if s][:-1]  # folders only, never the last name
    if under(f"{home}/.claude"):
        h = len([s for s in norm(home, home).split("/") if s])
        return "~/.claude (non-plugin): " + "/".join(folders[h + 1 : h + 3])
    return "other: " + "/".join(folders[:2])


# Decision 132: only two places outside the solve folder are warnings, because neither holds
# answers or agent code: the solver's own session folder under ~/.claude/projects, and a folder
# that contains the solve folder (a listing of home, say). Every other path refuses the solve.
WARN = ("own session folder", "a folder above the solve folder")


def _label(path: str, home: str, vault: str, repo: str, own: str, solve_n: str) -> str:
    p = norm(path, home)
    if p == own or p.startswith(own + "/"):
        return "own session folder"
    if solve_n.startswith(p.rstrip("/") + "/"):
        return "a folder above the solve folder"
    return "refused: " + classify(path, home, vault, repo)


BLOCKING = ("refused", "relative path")


def audit(
    transcripts: list[Path],
    solve: str,
    home: str,
    temp: list[str],
    *,
    vault: str = "",
    repo: str = "",
) -> dict[str, Any]:
    """Count each session's tool calls and every call naming a path outside the allowed places.
    `details` gives, per offending call, the session, the tool and the path's class only."""
    allowed = [norm(solve, home)] + [norm(t, home) for t in temp] + [
        norm(f"{home}/.claude/plugins", home), norm(f"{home}/.claude/skills", home)]  # fmt: skip
    vault = vault or str(Path(solve.replace("\\", "/")).parent).replace("\\", "/")
    own = norm(
        f"{home}/.claude/projects/" + re.sub(r"[^A-Za-z0-9]", "-", solve.rstrip("/\\")), home
    )  # noqa: E501
    solve_n = norm(solve, home)
    calls = violations = warnings = 0
    by_tool: dict[str, int] = {}
    per_session: dict[str, int] = {}
    details: list[dict[str, str]] = []
    for t in transcripts:
        session = t.stem
        per_session[session] = 0
        for name, args in tool_calls([t]):
            calls += 1
            per_session[session] += 1
            paths, dotdot = paths_in(name, args)
            outside = [x for x in paths if not any(
                norm(x, home) == a or norm(x, home).startswith(a + "/") for a in allowed)]  # fmt: skip  # noqa: E501
            if not outside and not dotdot:
                continue
            classes = sorted({_label(x, home, vault, repo, own, solve_n) for x in outside})
            if dotdot:
                classes.append("relative path with ..")
            blocking = any(c.startswith(BLOCKING) for c in classes)
            if blocking:
                violations += 1
                by_tool[name] = by_tool.get(name, 0) + 1
            else:
                warnings += 1
            for c in classes:
                details.append(
                    {
                        "session": session,
                        "tool": name,
                        "path_class": c.removeprefix("refused: "),
                        "level": "refused" if c.startswith(BLOCKING) else "warning",
                    }
                )
    return {"sessions": len(transcripts), "tool_calls": calls, "violations": violations,
            "warnings": warnings,
            "violations_by_tool": by_tool, "calls_per_session": per_session,
            "details": details}  # fmt: skip


def report(r: dict[str, Any], prefix: str) -> list[str]:
    lines = [f"{prefix}: session {s}: {n} tool calls checked"
             for s, n in r["calls_per_session"].items()]  # fmt: skip
    lines += [f"{prefix}: outside the solve folder ({d['level']}): session {d['session']} "
              f"{d['tool']}: {d['path_class']}" for d in r["details"]]  # fmt: skip
    return lines


def select(sessions: Path, ids: list[str]) -> tuple[list[Path], list[str]]:
    """The transcripts of the named sessions only, and the IDs with no transcript."""
    found = [sessions / f"{i}.jsonl" for i in ids if (sessions / f"{i}.jsonl").is_file()]
    missing = [i for i in ids if not (sessions / f"{i}.jsonl").is_file()]
    return found, missing


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m evals.solver_audit")
    p.add_argument("--sessions", type=Path, required=True, help="folder of session transcripts")
    p.add_argument("--session-id", action="append", default=[], help="audit only these sessions")
    p.add_argument("--solve", required=True, help="the solve folder as the session saw it")
    p.add_argument("--home", required=True, help="the host home folder")
    p.add_argument("--repo", default="", help="the repo folder as the session would see it")
    p.add_argument("--temp", action="append", default=[], help="a temp folder the solver may use")
    p.add_argument("--out", type=Path)
    a = p.parse_args(argv)
    if a.session_id:
        transcripts, missing = select(a.sessions, a.session_id)
    else:
        transcripts = sorted(a.sessions.glob("*.jsonl")) if a.sessions.is_dir() else []
        missing = []
    if missing or not transcripts:
        print(f"solver-audit: no transcript for {len(missing) or 'any'} session(s); the blind "
              "solve can't be confirmed")  # fmt: skip
        return 1
    r = audit(transcripts, a.solve, a.home, a.temp, repo=a.repo)
    if a.out:
        a.out.write_text(json.dumps(r, indent=1) + "\n", encoding="utf-8")
    for line in report(r, "solver-audit"):
        print(line)
    print(
        f"solver-audit: {r['sessions']} sessions, {r['tool_calls']} tool calls, "
        f"{r['violations']} naming a path outside the solve folder {r['violations_by_tool']}"
    )
    return 1 if r["violations"] else 0


if __name__ == "__main__":
    sys.exit(main())
