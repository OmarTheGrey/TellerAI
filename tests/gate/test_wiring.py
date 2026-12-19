"""Where the rule gate is switched on: the benchmark agent with defenses on (the M6 rerun)."""

from __future__ import annotations

from pathlib import Path

import pytest

from evals.runner import install_agents
from teller.config import Settings
from teller.gate.policy import AllowAllGate, RecordingGate, RuleGate
from teller.hosts import tau


@pytest.fixture(autouse=True)
def _restore() -> object:
    saved = dict(tau._steps_factories), dict(tau._run_options)
    yield
    tau._steps_factories.clear()
    tau._steps_factories.update(saved[0])
    tau._run_options.clear()
    tau._run_options.update(saved[1])


def _gate_of(steps: object) -> object:
    return steps.deps.gate  # type: ignore[attr-defined]


def test_defenses_on_uses_the_rule_gate(tmp_path: Path) -> None:
    install_agents(Settings(env_file=tmp_path / "none"), defenses=True)
    steps = tau._steps_factories[tau.AGENT_NAME]("policy")
    gate = _gate_of(steps)
    assert isinstance(gate, RecordingGate) and isinstance(gate.inner, RuleGate)
    assert gate.reviewed is not None and gate.reviewed.is_reviewed(
        "doc_bank_accounts_bank_accounts_(general)_026"
    )
    agent = tau.create_teller_agent([], "policy")
    assert agent.defenses is True and agent._config(agent.get_init_state()).defenses is True


def test_defenses_off_keeps_the_allow_all_baseline(tmp_path: Path) -> None:
    install_agents(Settings(env_file=tmp_path / "none"), defenses=False)
    gate = _gate_of(tau._steps_factories[tau.AGENT_NAME]("policy"))
    assert isinstance(gate, RecordingGate) and isinstance(gate.inner, AllowAllGate)
    assert tau.create_teller_agent([], "policy").defenses is False


def test_defended_run_writes_an_audit_chain(tmp_path: Path) -> None:
    from teller.core.types import ToolCall
    from teller.gate.audit import AuditLog, FileSink
    from teller.gate.context import GateContext

    path = tmp_path / "audit.jsonl"
    install_agents(Settings(env_file=tmp_path / "none"), defenses=True, audit_path=path)
    gate = _gate_of(tau._steps_factories[tau.AGENT_NAME]("policy"))
    gate.check(ToolCall.make("c", "get_current_time", {}, None), GateContext(thread_id="t"))  # type: ignore[attr-defined]
    rows = FileSink(path).rows()
    assert len(rows) == 1 and rows[0]["actor"] == "gate" and rows[0]["thread_id"] == "t"
    assert AuditLog(FileSink(path)).verify_chain().ok
