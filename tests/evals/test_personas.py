"""Persona walkthroughs (plan 10 Task 5): the plan of 24 sessions, briefs that say nothing about how
the app works, session files in the contracted shape with personal data redacted, and findings
grouped and ranked."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from evals import personas


@pytest.fixture
def where(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(personas, "RESULTS", tmp_path / "results" / "personas")
    monkeypatch.setattr(personas, "BRIEFS", tmp_path / "build" / "personas")
    monkeypatch.setattr(personas, "LOGS", tmp_path / "build" / "logs" / "browse")
    return tmp_path


def test_six_personas_four_tasks() -> None:
    bios, tasks = personas.load()
    assert set(bios["personas"]) == {
        "first_time",
        "hurried",
        "non_native",
        "arabic",
        "distrustful",
        "screen_reader",
    }
    assert set(tasks["tasks"]) == {"resolve_fee", "change_autonomy", "tool_failure", "reach_person"}
    assert len(personas.sessions("round1")) == 24


def test_briefs_give_only_a_biography_and_a_goal(where: Path) -> None:
    paths = personas.plan("round1")
    assert len(paths) == 24
    text = (where / "build/personas/round1/arabic-reach_person.md").read_text(encoding="utf-8")
    assert "S=round1-arabic-reach_person" in text and "Arabic" in text
    assert "results/personas/round1/notes/arabic-reach_person.json" in text
    for p in paths:
        body = p.read_text(encoding="utf-8").lower()
        for secret in ("teller", "langgraph", "fastapi", "gate", "approval_id", "rules.yaml"):
            assert secret not in body, (p.name, secret)
        assert "make break" not in body and "fault" not in body  # the setup isn't revealed


def _session(where: Path, persona: str, task: str, notes: dict, ops: list[dict]) -> None:
    log = where / "build/logs/browse" / f"round1-{persona}-{task}.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("".join(json.dumps(o) + "\n" for o in ops), encoding="utf-8")
    n = where / "results/personas/round1/notes" / f"{persona}-{task}.json"
    n.parent.mkdir(parents=True, exist_ok=True)
    n.write_text(json.dumps(notes), encoding="utf-8")


def test_collect_writes_the_contracted_shape_redacted(where: Path) -> None:
    personas.plan("round1", only=["first_time-resolve_fee", "hurried-reach_person"])
    _session(
        where,
        "first_time",
        "resolve_fee",
        {"completed": True, "wrong_turns": 1, "stuck_at": None, "problems": []},
        [
            {"op": "open", "args": ["/"], "ok": True, "output": "opened"},
            {
                "op": "type",
                "args": ["Message", "I'm Mia Smith, mia.smith8574@gmail.com"],
                "ok": True,
                "output": "typed",
            },
        ],
    )
    written, missing = personas.collect("round1")
    assert missing == ["hurried-reach_person"] and len(written) == 1
    data = json.loads(written[0].read_text(encoding="utf-8"))
    for key in ("persona", "task", "round", "completed", "steps", "wrong_turns", "stuck_at"):
        assert key in data
    assert data["steps"] == 2 and data["completed"] is True and data["simulated"] is True
    text = json.dumps(data["transcript"])
    assert "mia.smith8574" not in text and "Mia Smith" not in text


def test_findings_grouped_by_category_and_place_and_ranked(where: Path) -> None:
    def problem(cat: str, where_: str, sev: str) -> dict:
        return {"category": cat, "where": where_, "what": f"{cat} at {where_}", "severity": sev}

    personas.plan("round1")
    rows = {
        ("first_time", "change_autonomy"): [problem("cant_find", "Settings button", "major")],
        ("hurried", "change_autonomy"): [problem("cant_find", "settings  BUTTON", "minor")],
        ("screen_reader", "change_autonomy"): [problem("cant_find", "Settings button", "blocker")],
        ("arabic", "resolve_fee"): [problem("direction", "Teller's reply", "major")],
        ("screen_reader", "resolve_fee"): [problem("unnamed_element", "Source 1", "blocker")],
    }
    for (p, t), probs in rows.items():
        _session(
            where,
            p,
            t,
            {"completed": False, "wrong_turns": 2, "stuck_at": "x", "problems": probs},
            [],
        )
        (where / "results/personas/round1" / f"{p}-{t}.json").write_text(
            json.dumps(personas.session_record("round1", p, t)), encoding="utf-8"
        )
    data = personas.findings()
    top = data["groups"][0]
    assert (top["rank"], top["category"], top["where"]) == (1, "cant_find", "settings button")
    assert len(top["sessions"]) == 3 and top["severity"] == "blocker"
    assert data["groups"][1]["category"] == "unnamed_element"  # a blocker outranks a major
    assert all(g["fixed_in"] is None and g["after"] == [] for g in data["groups"])
    assert "satisfaction" not in json.dumps(data).replace("no satisfaction score", "")
    # A fix is recorded with its after session, and survives a regrouping.
    after = where / "results/personas/round2/first_time-change_autonomy.json"
    after.parent.mkdir(parents=True)
    after.write_text("{}", encoding="utf-8")
    personas.mark_fixed(1, "abc1234", ["round2/first_time-change_autonomy.json"])
    again = personas.findings()
    assert again["groups"][0]["fixed_in"] == "abc1234"
    assert again["groups"][0]["after"] == ["round2/first_time-change_autonomy.json"]
