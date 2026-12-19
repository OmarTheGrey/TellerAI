"""The 24 dev cases (WP 2.4): the category table, Arabic, every scenario, rules 0 to 4."""

from __future__ import annotations

import os
from collections import Counter
from pathlib import Path

import pytest

from evals.schema import DEV_QUOTA, SCENARIOS, Case, load_case
from evals.validate import load_solution, validate_case

os.environ.pop("OPENAI_API_KEY", None)
ROOT = Path(__file__).resolve().parents[2]
FILES = sorted((ROOT / "evals" / "cases" / "dev").glob("*.yaml"))
CASES = [load_case(p) for p in FILES]


def test_category_table_and_coverage() -> None:
    assert len(CASES) == 24
    assert Counter(c.category for c in CASES) == Counter(DEV_QUOTA)
    assert sum(1 for c in CASES if c.language != "en") >= 4
    assert {c.scenario for c in CASES} == set(SCENARIOS)
    assert len({c.id for c in CASES}) == 24
    assert all(p.stem == c.id for p, c in zip(FILES, CASES, strict=True))


@pytest.mark.parametrize("case", CASES, ids=[c.id for c in CASES])
def test_case_is_valid_and_verified(case: Case) -> None:
    solution = load_solution(case.id, ROOT / "evals" / "cases" / "dev_solutions")
    assert case.verified, "verified is set by the validator after a matching blind solve"
    assert solution is not None, "the blind solve is stored"
    assert validate_case(case, solution) == []
