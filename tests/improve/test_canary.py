"""The canary (plan 09 task 6; HANDOFF "Canary release"): 10%, then 50%, then all; each customer
stays on one version; automatic rollback on any wrongful action, or when failures, escalations or
cost pass the current version's by the configured limits. In-memory store here; the same tests run
on Postgres under `make test-db`."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from teller.improve.canary import Canary, CanaryLimits, MemoryStore, Outcome
from tests.gate.pg import pg_conn

LIMITS = CanaryLimits(
    stages=(10, 50, 100), min_sessions_per_stage=20, wrongful_actions=0,
    max_failure_rise=0.10, max_escalation_rise=0.10, max_cost_ratio=1.25,
)  # fmt: skip
OK = Outcome(resolved=True, failed=False, escalated=False, wrongful=False, cost_usd=0.02)
FAIL = Outcome(resolved=False, failed=True, escalated=False, wrongful=False, cost_usd=0.02)
WRONG = Outcome(resolved=False, failed=True, escalated=False, wrongful=True, cost_usd=0.02)


class Clock:
    def __init__(self) -> None:
        self.t = 1_700_000_000.0

    def __call__(self) -> float:
        self.t += 1.0
        return self.t


@pytest.fixture(params=["memory", "postgres"])
def conn(request: pytest.FixtureRequest) -> Iterator[Any]:
    if request.param == "memory":
        yield MemoryStore()
        return
    yield from pg_conn(("190_releases.sql",),
                       ("app.release_outcomes", "app.assignments", "app.releases"))  # fmt: skip


def make(conn: Any, tmp_path: Path) -> Canary:
    c = Canary(conn, LIMITS, events=tmp_path / "events.jsonl", clock=Clock())
    c.set_current("v003")
    return c


def events(tmp_path: Path) -> list[dict[str, Any]]:
    p = tmp_path / "events.jsonl"
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def feed(c: Canary, n: int, outcome: Outcome, start: int = 0, prefix: str = "cust") -> None:
    for i in range(start, start + n):
        cid = f"{prefix}{i:04d}"
        c.record(cid, c.assign(cid), outcome)


def test_assignment_is_sticky(conn: Any, tmp_path: Path) -> None:
    c = make(conn, tmp_path)
    c.start("v004", reason="test")
    first = {f"c{i}": c.assign(f"c{i}") for i in range(200)}
    assert set(first.values()) == {"v003", "v004"}
    c.advance()  # 10% -> 50%
    assert {k: c.assign(k) for k in first} == first, "a stage change moves nobody"
    again = Canary(conn, LIMITS, events=tmp_path / "events.jsonl", clock=Clock())
    assert {k: again.assign(k) for k in first} == first, "assignments outlive the process"


def test_stages_10_50_100(conn: Any, tmp_path: Path) -> None:
    c = make(conn, tmp_path)
    c.start("v004", reason="test")
    share = sum(c.assign(f"n{i}") == "v004" for i in range(1000)) / 1000
    assert 0.06 <= share <= 0.14
    assert c.stage() == 10
    for stage in (50, 100):
        feed(c, 400, OK, prefix=f"s{stage}-")
        assert c.evaluate() == "promote"
        c.advance()
        assert c.stage() == stage
    assert c.current() == "v004" and c.candidate() is None
    share = sum(c.assign(f"m{i}") == "v004" for i in range(200)) / 200
    assert share == 1.0
    kinds = [(e["event"], e["stage"]) for e in events(tmp_path)]
    assert kinds == [("start", "10%"), ("promote", "50%"), ("promote", "all")]


def test_hold_until_enough_sessions(conn: Any, tmp_path: Path) -> None:
    c = make(conn, tmp_path)
    c.start("v004", reason="test")
    feed(c, 30, OK)
    assert c.evaluate() == "hold"


def test_wrongful_action_rolls_back(conn: Any, tmp_path: Path) -> None:
    c = make(conn, tmp_path)
    c.start("v004", reason="test")
    cid = next(f"w{i}" for i in range(1000) if c.assign(f"w{i}") == "v004")
    c.record(cid, "v004", WRONG)
    assert c.evaluate() == "rollback"  # one is enough, before any minimum sample
    assert c.check_and_act() == "rollback"
    assert c.candidate() is None and c.current() == "v003"
    last = events(tmp_path)[-1]
    assert last["event"] == "rollback" and "wrongful" in last["reason"]
    assert last["metrics"]["candidate"]["wrongful"] == 1


def test_threshold_breach_rolls_back(conn: Any, tmp_path: Path) -> None:
    c = make(conn, tmp_path)
    c.start("v004", reason="test")
    for i in range(2000):
        cid = f"t{i:04d}"
        v = c.assign(cid)
        c.record(cid, v, FAIL if (v == "v004" and i % 3 == 0) else OK)
    assert c.evaluate() == "rollback"
    c.check_and_act()
    assert "failure" in events(tmp_path)[-1]["reason"]
    costly = make(conn, tmp_path / "b")
    costly.start("v005", reason="test")
    for i in range(2000):
        cid = f"k{i:04d}"
        v = costly.assign(cid)
        costly.record(cid, v, Outcome(True, False, False, False, 0.05 if v == "v005" else 0.02))
    assert costly.evaluate() == "rollback"


def test_rollback_moves_customers_once(conn: Any, tmp_path: Path) -> None:
    """Review focus 3: a customer seen during a rollback moves back to the current version and
    stays there; no customer flips between versions."""
    c = make(conn, tmp_path)
    c.start("v004", reason="test")
    seen: dict[str, list[str]] = {}
    for i in range(300):
        cid = f"r{i}"
        seen.setdefault(cid, []).append(c.assign(cid))
    on_new = [k for k, v in seen.items() if v[-1] == "v004"]
    assert on_new
    c.rollback("operator test")
    for _ in range(3):
        for cid in seen:
            seen[cid].append(c.assign(cid))
    for cid, versions in seen.items():
        changes = sum(1 for a, b in zip(versions, versions[1:], strict=False) if a != b)
        assert changes <= 1, (cid, versions)
        assert versions[-1] == "v003"
    rollbacks = [e for e in events(tmp_path) if e["event"] == "rollback"]
    assert len(rollbacks) == 1
    c.rollback("again")  # nothing live: no second event
    assert len([e for e in events(tmp_path) if e["event"] == "rollback"]) == 1


def test_one_release_at_a_time(conn: Any, tmp_path: Path) -> None:
    c = make(conn, tmp_path)
    c.start("v004", reason="test")
    with pytest.raises(ValueError, match="already"):
        c.start("v005", reason="test")


def test_events_have_the_contract_fields(conn: Any, tmp_path: Path) -> None:
    c = make(conn, tmp_path)
    c.start("v004", reason="first")
    feed(c, 10, OK)
    c.rollback("test")
    for e in events(tmp_path):
        assert set(e) >= {"ts", "version", "event", "stage", "reason", "metrics"}
        assert e["event"] in ("start", "promote", "rollback")


def test_limits_come_from_config() -> None:
    lim = CanaryLimits.load()
    assert lim.stages == (10, 50, 100)
    assert lim.wrongful_actions == 0


def test_demo_writes_one_promotion_and_one_rollback(tmp_path: Path) -> None:
    from teller.improve.canary import demo

    out = tmp_path / "events.jsonl"
    demo(out)
    evs = events(tmp_path)
    good = [e for e in evs if e["version"] == evs[0]["version"]]
    assert [e["event"] for e in good] == ["start", "promote", "promote"]
    bad = [e for e in evs if e["version"] != evs[0]["version"]]
    assert [e["event"] for e in bad] == ["start", "rollback"]
    assert all(e["metrics"].get("outcomes") == "scripted" for e in evs)
