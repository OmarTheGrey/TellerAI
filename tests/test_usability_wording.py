"""docs/usability.md (plan 10 Task 6; HANDOFF "Usability checks"): written as simulated
walkthroughs, with no satisfaction score, naming no person, and a real-user count that matches the
sessions on disk."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "usability.md"
REAL = ROOT / "results" / "usability" / "real"
WORDS = {"none": 0, "no": 0, "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5}


def text() -> str:
    return DOC.read_text(encoding="utf-8")


def test_says_simulated() -> None:
    t = text()
    assert "simulated walkthroughs" in t.lower()
    assert "persona" in t.lower()


def test_no_satisfaction_score() -> None:
    t = text().lower()
    # The only mention of satisfaction is the statement that no score is reported.
    for line in t.splitlines():
        if "satisfaction" in line:
            assert "no satisfaction score" in line or "satisfaction measures nothing" in line, line
    for pattern in (
        r"\bsus\b",
        r"\bnps\b",
        r"\d(\.\d)?\s*/\s*(5|10)\b",
        r"\bstars?\b",
        r"\bcsat\b",
    ):
        assert not re.search(pattern, t), pattern


def test_names_no_person() -> None:
    t = text()
    assert not re.search(r"\b(tested|reviewed|tried|checked|labelled) by\b", t, re.I)
    assert not re.search(r"\bparticipants?\b", t, re.I)
    # No two capitalized words in a row except the phrases this page uses on purpose.
    allowed = {"Real people", "Not run", "Each persona", "Groups are", "Visual problems"}
    pairs = set(re.findall(r"\b([A-Z][a-z]+ [A-Z][a-z]+)\b", t))
    assert pairs <= allowed, pairs - allowed


def test_real_user_count_equals_sessions_on_disk() -> None:
    m = re.search(r"Real-person sessions:\s*(\w+)", text())
    assert m, "the page must state how many real-person sessions there are"
    stated = int(m.group(1)) if m.group(1).isdigit() else WORDS[m.group(1).lower()]
    on_disk = len(list(REAL.glob("*.json"))) if REAL.is_dir() else 0
    assert stated == on_disk
