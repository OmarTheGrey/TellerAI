"""The worker behind POST /hooks/improve (plan 09 task 5; HANDOFF "Automatic loop"): a shared
secret, one run at a time, a cooldown, a spending cap; refusals are logged; the improver's writes
are limited to prompts, lessons, exemplars and its own records. Every run here is scripted."""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from teller.improve.guard import WriteRefused, check_writable
from teller.improve.worker import CappedBudget, ImproveWorker, SpendCapReached, router

SECRET = "s3cret-hook-value"


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


def client(worker: ImproveWorker) -> TestClient:
    app = FastAPI()
    app.include_router(router(worker))
    return TestClient(app)


def post(c: TestClient, secret: str | None = SECRET, header: str = "x-teller-hook-secret") -> Any:
    headers = {header: secret} if secret is not None else {}
    if header == "authorization" and secret is not None:
        headers = {"authorization": f"Bearer {secret}"}
    return c.post("/hooks/improve", json={"source": "test"}, headers=headers)


def worker(run: Any = None, **kw: Any) -> ImproveWorker:
    return ImproveWorker(
        secret=SECRET,
        run=run or (lambda payload, budget: {"ok": True}),
        clock=kw.pop("clock", Clock()),
        cooldown_s=kw.pop("cooldown_s", 600),
        spend_cap_usd=kw.pop("spend_cap_usd", 1.0),
        background=False,
        **kw,
    )


def test_hook_needs_secret(caplog: pytest.LogCaptureFixture) -> None:
    ran: list[Any] = []
    w = worker(run=lambda p, b: ran.append(p) or {})
    c = client(w)
    with caplog.at_level(logging.WARNING, logger="teller.improve.worker"):
        assert post(c, None).status_code == 401
        assert post(c, "not-the-secret-xyz").status_code == 401
    assert ran == []
    assert sum("refused" in r.getMessage() for r in caplog.records) == 2
    assert "not-the-secret-xyz" not in caplog.text and SECRET not in caplog.text
    assert post(c, SECRET, "authorization").status_code == 202
    assert len(ran) == 1


def test_no_configured_secret_refuses_everything() -> None:
    w = ImproveWorker(secret=None, run=lambda p, b: {}, background=False)
    assert post(client(w), "").status_code == 503
    assert post(client(w), SECRET).status_code == 503


def test_one_run_at_a_time() -> None:
    """Review focus 2: two requests together; one runs, the other is refused."""
    started, release = threading.Event(), threading.Event()

    def slow(payload: Any, budget: Any) -> dict[str, Any]:
        started.set()
        release.wait(5)
        return {}

    w = ImproveWorker(
        secret=SECRET, run=slow, clock=Clock(), cooldown_s=0, spend_cap_usd=1.0, background=True
    )
    c = client(w)
    assert post(c).status_code == 202
    assert started.wait(5)
    second = post(c)
    assert second.status_code == 409 and "in progress" in second.json()["detail"]
    release.set()
    w.wait(5)
    assert post(c).status_code == 202
    w.wait(5)


def test_cooldown_enforced() -> None:
    clock = Clock()
    w = worker(clock=clock, cooldown_s=600)
    c = client(w)
    assert post(c).status_code == 202
    clock.t += 599
    r = post(c)
    assert r.status_code == 429 and r.headers.get("retry-after") == "1"
    clock.t += 1
    assert post(c).status_code == 202


def test_spending_cap_enforced() -> None:
    def greedy(payload: Any, budget: CappedBudget) -> dict[str, Any]:
        for _ in range(10):
            budget.record(0.3, 1)
        return {"finished": True}

    w = worker(run=greedy, spend_cap_usd=1.0)
    assert post(client(w)).status_code == 202
    last = w.history[-1]
    assert last["status"] == "stopped: spending cap"
    assert 1.0 < last["spent_usd"] <= 1.0 + 0.3 + 1e-9  # stopped at the record that passed it
    b = CappedBudget(1.0)
    b.record(0.6, 1)
    assert b.available() == pytest.approx(0.4)
    with pytest.raises(SpendCapReached):
        b.record(0.5, 1)


def test_a_failed_run_is_logged_and_the_lock_released() -> None:
    def broken(payload: Any, budget: Any) -> dict[str, Any]:
        raise RuntimeError("boom")

    w = worker(run=broken, cooldown_s=0)
    c = client(w)
    assert post(c).status_code == 202
    assert w.history[-1]["status"].startswith("failed")
    assert post(c).status_code == 202


@pytest.mark.parametrize(
    "path",
    [
        "src/teller/gate/rules.yaml",
        "src/teller/gate/policy.py",
        "src/teller/tools/catalogue.yaml",
        "evals/metrics.py",
        "evals/gate.py",
        "evals/thresholds.yaml",
        "evals/splits/SPLITS.sha256",
        "evals/cases/dev/dev_freeze_misplaced_card.yaml",
        "prompts/v003/planner.md",
        "prompts/RELEASED.json",
        "../outside.txt",
    ],
)
def test_improver_cannot_write_gate_rules_tools_graders_or_splits(path: str) -> None:
    with pytest.raises(WriteRefused):
        check_writable(Path(path))


@pytest.mark.parametrize(
    "path",
    [
        "prompts/v099/planner.md",
        "prompts/memory/snapshot-abc.json",
        "prompts/_search/x/planner.md",
        "results/canary/events.jsonl",
        "results/budget/ledger.jsonl",
    ],
)
def test_improver_can_write_prompts_lessons_and_its_records(path: str) -> None:
    check_writable(Path(path))


class Verdict:
    def __init__(self, passed: bool) -> None:
        self.passed = passed

    def to_dict(self) -> dict[str, Any]:
        return {"passed": self.passed}


class FakeCanary:
    def __init__(self) -> None:
        self.started: list[str] = []

    def start(self, version: str, *, reason: str) -> None:
        self.started.append(version)


def test_improve_once_releases_only_what_the_gate_passes() -> None:
    from teller.improve.worker import improve_once

    released: list[str] = []

    def release(version: str, parent: str, reason: str, analysis: Any) -> None:
        released.append(version)

    canary = FakeCanary()
    out = improve_once(
        {"source": "alert"},
        CappedBudget(1.0),
        search=lambda b: {"draft_version": "v005"},
        gate=lambda v: Verdict(True),
        release=release,
        canary=canary,
    )
    assert out["released"] and released == ["v005"] and canary.started == ["v005"]
    out = improve_once(
        {},
        CappedBudget(1.0),
        search=lambda b: {"draft_version": "v006"},
        gate=lambda v: Verdict(False),
        release=release,
        canary=canary,
    )
    assert not out["released"] and released == ["v005"]
    out = improve_once(
        {},
        CappedBudget(1.0),
        search=lambda b: {"draft_version": None},
        gate=lambda v: Verdict(True),
        release=release,
        canary=canary,
    )
    assert not out["released"] and "no candidate" in out["outcome"]
