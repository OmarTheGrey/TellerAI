"""The one reading of .env shared by every reader (M0 review I12; decision 105).

- A line is `NAME=value`, optionally preceded by `export ` and with spaces around `=`.
- The first occurrence of a name wins.
- A quoted value ('...' or "...") is the text inside the quotes; anything after them is ignored.
- An unquoted value ends at whitespace followed by `#` (a comment); outer spaces are trimmed.
- CR characters are ignored, so CRLF files read like LF files.

scripts/supervisor/env_lib.sh implements the same rule for host-side scripts, and
tests/test_envfile.py checks that both agree.
"""

from __future__ import annotations

import re
from pathlib import Path

_LINE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$")
_MODEL_ANY = re.compile(r"^\s*(?:export\s+)?TELLER_MODEL")
_MODEL_EXACT = re.compile(r"^TELLER_MODEL[A-Z_]*=")


def _value(raw: str) -> str:
    stripped = raw.lstrip()
    if stripped[:1] in ("'", '"'):
        end = stripped.find(stripped[0], 1)
        return stripped[1:] if end < 0 else stripped[1:end]
    # The comment rule applies before leading spaces are trimmed, so `NAME=   # note` is empty.
    return re.sub(r"\s+#.*$", "", raw).strip()


def _lines(text: str) -> list[str]:
    return text.replace("\r", "").split("\n")


def parse(text: str) -> dict[str, str]:
    """Names to values, first occurrence winning."""
    out: dict[str, str] = {}
    for line in _lines(text):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = _LINE.match(line)
        if m and m.group(1) not in out:
            out[m.group(1)] = _value(m.group(2))
    return out


def problems(text: str) -> list[str]:
    """Lines a reader could disagree about: duplicate names, and any TELLER_MODEL* line not
    written exactly `TELLER_MODEL...=value` at the start of the line. Names only, never values."""
    found: list[str] = []
    seen: set[str] = set()
    for n, line in enumerate(_lines(text), start=1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if _MODEL_ANY.match(line) and not _MODEL_EXACT.match(line):
            found.append(f"line {n}: a TELLER_MODEL* line must start with the name and '='")
        m = _LINE.match(line)
        if m:
            if m.group(1) in seen:
                found.append(f"line {n}: {m.group(1)} is set more than once")
            seen.add(m.group(1))
    return found


def read(path: Path) -> dict[str, str]:
    """parse() of a file, or {} when it doesn't exist."""
    if not path.is_file():
        return {}
    return parse(path.read_text(encoding="utf-8", errors="replace"))
