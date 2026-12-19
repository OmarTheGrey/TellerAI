"""`make browse S=<session> DO='<command>'`: one command to the browser that keeps a session per
name (web/scripts/browse.mjs, the `browse` service). Plan 10 Task 5.

Commands: `open <url>`, `read` (the page as an accessibility tree), `click "<name>"`,
`type "<name>" "<text>"`, `wait <seconds>`. Prints what happened, or the page for `read`.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shlex
import sys
import urllib.error
import urllib.request
from typing import Any

NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,80}$")
ARITY = {"open": (0, 1), "read": (0, 0), "click": (1, 1), "type": (2, 2), "wait": (1, 1)}
USAGE = (
    "usage: make browse S=<session> DO='open <url>' | 'read' | 'click \"<name>\"' | "
    "'type \"<name>\" \"<text>\"' | 'wait <seconds>'"
)
TIMEOUT_S = 90.0


class BrowseError(ValueError):
    pass


def parse(do: str) -> dict[str, Any]:
    """`click "Talk to a person"` -> {"op": "click", "args": ["Talk to a person"]}."""
    try:
        words = shlex.split(do or "")
    except ValueError as e:
        raise BrowseError(f"can't read the command: {e}") from e
    if not words:
        raise BrowseError(USAGE)
    op, args = words[0].lower(), words[1:]
    if op not in ARITY:
        raise BrowseError(f"unknown command {op!r}. {USAGE}")
    lo, hi = ARITY[op]
    if not lo <= len(args) <= hi:
        raise BrowseError(f"{op} takes {lo if lo == hi else f'{lo} to {hi}'} argument(s). {USAGE}")
    if op == "wait":
        try:
            float(args[0])
        except ValueError as e:
            raise BrowseError("wait takes a number of seconds") from e
    return {"op": op, "args": args}


def send(session: str, command: dict[str, Any], url: str | None = None) -> dict[str, Any]:
    if not NAME.fullmatch(session or ""):
        raise BrowseError("S must be a session name: letters, digits, '.', '_' or '-'")
    base = (url or os.environ.get("BROWSE_URL", "http://browse:9333")).rstrip("/")
    body = json.dumps({"session": session, "command": command}).encode()
    req = urllib.request.Request(
        f"{base}/do", data=body, headers={"content-type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as res:
            return dict(json.loads(res.read()))
    except urllib.error.HTTPError as e:
        return dict(json.loads(e.read() or b"{}"))


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    session = argv[0] if argv else os.environ.get("BROWSE_S", "")
    do = argv[1] if len(argv) > 1 else os.environ.get("BROWSE_DO", "")
    if len(argv) <= 1 and os.environ.get("BROWSE_DO_FILE"):
        do = Path(os.environ["BROWSE_DO_FILE"]).read_text(encoding="utf-8")
    try:
        out = send(session, parse(do))
    except BrowseError as e:
        print(f"browse: {e}", file=sys.stderr)
        return 2
    except OSError as e:
        print(f"browse: the browser isn't reachable ({e}); make browse starts it", file=sys.stderr)
        return 3
    if not out.get("ok"):
        print(f"browse: {out.get('error', 'failed')}", file=sys.stderr)
        return 1
    print(out["output"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
