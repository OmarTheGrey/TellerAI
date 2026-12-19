"""Root-cause analyses (plan 09 task 3; HANDOFF "Root-cause analyses"): three or more in
`docs/rca/`, six sections each, each about a different part of the system, each with before and
after results and an interval. The real analyses come from the paid `rca` run; until they exist the
two named tests skip with that reason, and the checker itself is tested on fixtures."""

from __future__ import annotations

from pathlib import Path

import pytest

from evals.rca_check import RCA_DIR, analyses, check, check_file

GOOD = """# {n:02d}: {title}

**Part:** {part}

## Symptom
Pass rate on S2 was 0.40 (results/learning/off/runs.jsonl, cases dev_freeze_misplaced_card).

## Cause
The planner skipped the search step; trace 3f2a shows it.

## Ruled out
The retriever: the right document ranked first in every search.

## Fix
Prompt version v00{v}: one planner line; the diff is in the commit abc1234.

## Result
results/rca/{n}/: before 0.40 [0.30, 0.50], after 0.62 [0.51, 0.72]; difference 0.22 [0.10, 0.35].

## Prevention
A new dev case and a test.
"""


def write(folder: Path, n: int, part: str) -> Path:
    p = folder / f"{n:02d}-example-{part.replace(' ', '-')}.md"
    p.write_text(GOOD.format(n=n, title="x", part=part, v=n + 4), encoding="utf-8")
    return p


def test_checker_accepts_three_good_analyses(tmp_path: Path) -> None:
    for n, part in enumerate(("retrieval", "planning", "tool use"), start=1):
        write(tmp_path, n, part)
    assert check(tmp_path) == []


def test_checker_finds_missing_sections_parts_and_intervals(tmp_path: Path) -> None:
    p = write(tmp_path, 1, "retrieval")
    p.write_text(p.read_text("utf-8").replace("## Ruled out", "## Notes"), encoding="utf-8")
    assert any("Ruled out" in x for x in check_file(p).problems)
    q = write(tmp_path, 2, "planning")
    q.write_text(q.read_text("utf-8").replace("[0.10, 0.35]", "").replace("[0.30, 0.50]", "")
                 .replace("[0.51, 0.72]", ""), encoding="utf-8")  # fmt: skip
    assert any("interval" in x for x in check_file(q).problems)
    write(tmp_path, 3, "planning")
    problems = check(tmp_path)
    assert any("different part" in x for x in problems)


def test_checker_needs_three(tmp_path: Path) -> None:
    write(tmp_path, 1, "retrieval")
    assert any("at least 3" in x for x in check(tmp_path))


needs_analyses = pytest.mark.skipif(
    len(analyses(RCA_DIR)) == 0,
    reason="docs/rca/ holds no analysis yet: they come from the paid rca run (orchestrator)",
)


@needs_analyses
def test_three_analyses_six_fields_each() -> None:
    files = analyses(RCA_DIR)
    assert len(files) >= 3
    for p in files:
        assert check_file(p).problems == [], p.name


@needs_analyses
def test_analyses_cover_three_different_parts() -> None:
    parts = {check_file(p).part for p in analyses(RCA_DIR)}
    assert len(parts) >= 3, parts
    assert check(RCA_DIR) == []
