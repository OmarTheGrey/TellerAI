"""make fix NOTE=... (WP 10.7, decision 202): a session on a reported problem, on its own branch,
then the checks. Only the dry run is tested here: a real run starts a paid session."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["bash", "scripts/fix.sh"], cwd=ROOT, capture_output=True, text=True,
                          env={**os.environ, **env}, check=False)  # fmt: skip


def test_empty_note_refused() -> None:
    for note in ("", "   "):
        r = run({"FIX_NOTE": note, "DRY_RUN": "1"})
        assert r.returncode == 2
        assert 'make fix NOTE="what went wrong"' in r.stderr


def test_dry_run_plans_a_capped_session_on_a_new_branch_then_the_checks() -> None:
    r = run({"FIX_NOTE": 'the "escalate" packet has no trace link', "DRY_RUN": "1",
             "FIX_BUDGET_USD": "3"})  # fmt: skip
    assert r.returncode == 0, r.stderr
    out = r.stdout
    assert "would create branch fix/" in out
    assert "claude -p" in out and "--max-budget-usd 3" in out
    assert '| the "escalate" packet has no trace link' in out
    assert "CLAUDE.md is binding" in out
    assert "make check; make submission-check" in out


def test_prompt_keeps_the_evaluation_rules() -> None:
    text = (ROOT / "build" / "prompts" / "fix.md").read_text(encoding="utf-8")
    for rule in ("failing test", "general cause", "Never change a grader", "heldout",
                 "Never push", "build/BLOCKED.md", "docs/decisions/"):  # fmt: skip
        assert rule in text, rule
