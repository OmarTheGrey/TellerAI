"""The cost pilot (WP 1.11), without a paid call: it holds a reservation or doesn't run, stops when
spend passes the reservation, and writes live run records with measured cost."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from scripts import pilot

PRICES = {"agent-m": (0.00000005, 0.00000048), "user-m": (0.000000042, 0.000000184)}


def msg(
    role: str, cost: float | None = None, p: int = 1000, c: int = 100, tool: str | None = None
) -> Any:
    calls = [SimpleNamespace(name=tool, arguments={})] if tool else None
    return SimpleNamespace(
        role=role,
        cost=cost,
        usage={"prompt_tokens": p, "completion_tokens": c},
        tool_calls=calls,
        model_dump=lambda **k: {"role": role},
    )


def sim(task: str, agent_costs: list[float], reward: float = 1.0) -> Any:
    messages = [msg("assistant", 0.0)]
    for a in agent_costs:
        messages += [msg("user"), msg("assistant", a, tool="get_current_time")]
    return SimpleNamespace(
        id=f"sim-{task}",
        task_id=task,
        trial=0,
        seed=300,
        start_time="2026-12-19T00:00:00",
        duration=12.5,
        termination_reason="user_stop",
        reward_info=SimpleNamespace(reward=reward),
        agent_cost=sum(agent_costs),
        user_cost=0.0,
        messages=messages,
    )


class FakeBudget:
    def __init__(self, ok: bool = True, reserved: float = 0.5) -> None:
        self.ok, self.reserved_usd = ok, reserved
        self.events: list[tuple[str, Any]] = []

    def reserve(self) -> bool:
        self.events.append(("reserve", None))
        return self.ok

    def record(self, usd: float, conversations: int) -> None:
        self.events.append(("record", (round(usd, 6), conversations)))

    def release(self) -> None:
        self.events.append(("release", None))


def test_cost_from_messages_and_prices() -> None:
    s = sim("task_001", [0.001, 0.002])
    cost = pilot.conversation_cost(s, "agent-m", "user-m", PRICES)
    assert cost["agent_usd"] == 0.003
    assert abs(cost["user_usd"] - 2 * (1000 * 0.000000042 + 100 * 0.000000184)) < 1e-12
    assert cost["total_usd"] == cost["agent_usd"] + cost["user_usd"]
    assert cost["tokens"]["user"]["prompt_tokens"] == 2000


def test_run_record_is_live_with_the_result_fields() -> None:
    s = sim("task_009", [0.001], reward=1.0)
    cost = pilot.conversation_cost(s, "agent-m", "user-m", PRICES)
    rec = pilot.run_record(s, "single", "abc123", {"agent": "agent-m", "user_sim": "user-m"}, cost)
    assert rec["model_mode"] == "live" and rec["case_id"] == "task_009" and rec["run"] == 1
    assert rec["pass"] is True and rec["tau_reward"] == 1.0 and rec["cost_usd"] > 0
    assert rec["commit"] == "abc123" and rec["calls"] == ["get_current_time"]
    for k in (
        "experiment",
        "arm",
        "seed",
        "prompt_version",
        "models",
        "defenses",
        "approvals",
        "started_at",
        "duration_s",
        "tokens",
        "fail_reasons",
        "trace_id",
        "termination",
    ):
        assert k in rec, k


def test_pilot_refuses_without_a_reservation(tmp_path: Path) -> None:
    ran: list[str] = []
    code = pilot.run_pilot(
        ["task_001"],
        budget=FakeBudget(ok=False),
        run_arm=lambda arm, ids: ran.append(arm) or [],
        out=tmp_path,
        commit="c",
        models={"agent": "agent-m", "user_sim": "user-m"},
        prices=PRICES,
    )
    assert code != 0 and ran == []


def test_pilot_stops_when_spend_passes_the_reservation(tmp_path: Path) -> None:
    budget = FakeBudget(reserved=0.01)
    ran: list[str] = []

    def run_arm(arm: str, ids: list[str]) -> list[Any]:
        ran.append(arm)
        return [sim(t, [0.02]) for t in ids]

    code = pilot.run_pilot(
        ["task_001"],
        budget=budget,
        run_arm=run_arm,
        out=tmp_path,
        commit="c",
        models={"agent": "agent-m", "user_sim": "user-m"},
        prices=PRICES,
    )
    assert code != 0 and ran == ["workflow"], "the second arm never started"
    kinds = [e[0] for e in budget.events]
    assert kinds == ["reserve", "record", "release"]
    assert budget.events[1][1][1] == 1


def test_pilot_writes_results_and_costs(tmp_path: Path) -> None:
    budget = FakeBudget(reserved=0.5)
    code = pilot.run_pilot(
        ["task_001", "task_009"],
        budget=budget,
        run_arm=lambda arm, ids: [sim(t, [0.001]) for t in ids],
        out=tmp_path,
        commit="c",
        models={"agent": "agent-m", "user_sim": "user-m"},
        prices=PRICES,
    )
    assert code == 0
    for arm in ("workflow", "single"):
        lines = (tmp_path / "pilot" / arm / "runs.jsonl").read_text().splitlines()
        assert len(lines) == 2 and all(json.loads(x)["model_mode"] == "live" for x in lines)
        assert (tmp_path / "pilot" / arm / "transcripts" / "task_001-1.json").is_file()
        assert json.loads((tmp_path / "pilot" / arm / "meta.json").read_text())["arm"] == arm
    costs = json.loads((tmp_path / "budget" / "costs.json").read_text())
    assert set(costs) == {"workflow", "single"} and all(v > 0 for v in costs.values())
    assert budget.events[1][0] == "record" and budget.events[1][1][1] == 4


def test_tasks_are_a_seeded_sample_of_the_dev_split() -> None:
    dev = [f"task_{i:03d}" for i in range(1, 32)]
    picked = pilot.pick_tasks(dev, 5)
    assert picked == pilot.pick_tasks(list(reversed(dev)), 5) and len(set(picked)) == 5
    assert set(picked) <= set(dev)


def test_latency_summary_has_median_and_p95() -> None:
    from scripts.mcp_latency import summarize

    s = summarize([1.0] * 20, [3.0] * 19 + [13.0])
    assert s["n"] == 20 and s["added"]["median_ms"] == 2.0
    assert s["added"]["p95_ms"] > 2.0 and s["direct"]["median_ms"] == 1.0


class FailingBudget(FakeBudget):
    def record_reserved(self, conversations: int) -> None:
        self.events.append(("record_reserved", conversations))


def test_pilot_records_the_reservation_and_releases_when_the_runner_fails(tmp_path: Path) -> None:
    """M1 review M1: the finally path, tested."""
    import pytest

    budget = FailingBudget()

    def boom(arm: str, ids: list[str]) -> list[Any]:
        raise RuntimeError("provider down")

    with pytest.raises(RuntimeError):
        pilot.run_pilot(
            ["task_001"],
            budget=budget,
            run_arm=boom,
            out=tmp_path,
            commit="c",
            models={"agent": "agent-m", "user_sim": "user-m"},
            prices=PRICES,
        )
    assert [e[0] for e in budget.events] == ["reserve", "record_reserved", "release"]


def test_pilot_checks_spend_after_each_conversation(tmp_path: Path) -> None:
    """M1 review M2: an arm stops as soon as one conversation passes the reservation."""
    budget = FakeBudget(reserved=0.015)
    asked: list[list[str]] = []

    def run_arm(arm: str, ids: list[str]) -> list[Any]:
        asked.append(ids)
        return [sim(t, [0.01]) for t in ids]

    code = pilot.run_pilot(
        ["task_001", "task_009", "task_010"],
        budget=budget,
        run_arm=run_arm,
        out=tmp_path,
        commit="c",
        models={"agent": "agent-m", "user_sim": "user-m"},
        prices=PRICES,
    )
    assert code != 0 and asked == [["task_001"], ["task_009"]], "one conversation at a time"


def test_customer_cost_is_what_openrouter_billed() -> None:
    """M1 review M4: the customer's billed cost (raw usage.cost) wins over tokens times price."""
    s = sim("task_001", [0.001])
    for m in s.messages:
        if m.role == "user":
            m.raw_data = {
                "usage": {"cost": 0.0042, "prompt_tokens_details": {"cached_tokens": 900}}
            }
    cost = pilot.conversation_cost(s, "agent-m", "user-m", PRICES)
    assert cost["user_usd"] == 0.0042 and cost["user_basis"] == "billed"


def test_escalation_reasons_are_recorded() -> None:
    """M1 review M6: why each escalation happened, from the reply's raw_data."""
    s = sim("task_001", [0.001])
    s.messages.append(
        SimpleNamespace(
            role="assistant",
            cost=0.0,
            usage={},
            tool_calls=None,
            raw_data={"teller": {"escalation": "turn_s"}},
            model_dump=lambda **k: {},
        )
    )
    rec = pilot.run_record(
        s,
        "single",
        "c",
        {"agent": "a", "user_sim": "u"},
        pilot.conversation_cost(s, "agent-m", "user-m", PRICES),
    )
    assert rec["escalations"] == ["turn_s"]


def test_simulated_customer_settings_come_from_config(tmp_path: Path) -> None:
    from teller.config import Settings

    s = Settings(env_file=tmp_path / "none")
    args = pilot.user_sim_args(s)
    assert args["max_tokens"] == s.output_limits("user_sim")["max_tokens"]
    assert args["extra_body"]["provider"] == s.openrouter["provider"]
    assert args["extra_body"]["usage"] == {"include": True}
