"""Where the improver may write (HANDOFF "Automatic loop": the loop can change only prompts, lessons
and exemplars; contracts section 15; decision 193).

`check_writable(path)` is the improver's own check, in front of every file it writes. It allows a
new or draft prompt folder under `prompts/` (never a released one, never the release ledger), the
lesson snapshots under `prompts/memory/`, and its own records: the budget ledger, the canary's
events and the prompt search's results. Everything else is refused, and in particular the gate and
its rules, the tools, the graders and evaluation code, the cases and the splits. The worker's
container mounts the repository read-only with only those folders writable, so the same limit
holds even for code that skips this check (`tests/compose/improver_writes.sh`).
"""

from __future__ import annotations

from pathlib import Path

from teller.prompts import PROMPTS_DIR

ROOT = PROMPTS_DIR.parent
WRITABLE = ("prompts", "results/budget", "results/canary", "results/gepa")


class WriteRefused(PermissionError):
    """The improver may not write there."""


def check_writable(path: Path, root: Path = ROOT) -> Path:
    """The resolved path when the improver may write it; WriteRefused otherwise."""
    p = (root / path).resolve() if not Path(path).is_absolute() else Path(path).resolve()
    try:
        rel = p.relative_to(root.resolve()).as_posix()
    except ValueError as e:
        raise WriteRefused(f"{path} is outside the repository") from e
    if not any(rel == w or rel.startswith(w + "/") for w in WRITABLE):
        raise WriteRefused(
            f"the improver may not write {rel}: only prompts, lessons, exemplars "
            "and its own records"
        )
    if rel.startswith("prompts/"):
        from teller.improve.registry import LEDGER, read_ledger

        parts = rel.split("/")
        if parts[1] == LEDGER or parts[1] in read_ledger(root / "prompts"):
            raise WriteRefused(f"{rel} belongs to a released version, which never changes")
    return p


def write_text(path: Path, text: str, root: Path = ROOT) -> Path:
    p = check_writable(path, root)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")
    return p
