"""The single-agent baseline runs a τ-bench dev task end to end through the benchmark host (WP 1.9).

The scripted model makes the task's reference calls; the scripted customer only opens the
conversation. The benchmark's environment runs every call, and the final database must equal the
one the benchmark's own grader builds by replaying the reference actions: reward 1 on a task graded
on database state.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from tau2.data_model.message import MultiToolMessage, UserMessage

from teller.baselines.single import single_agent_session
from teller.config import Settings
from teller.hosts.tau import TellerTauAgent

from ..core.scripted import ScriptedLLM, call, say

ROOT = Path(__file__).resolve().parents[2]
TASK = "task_075"
os.environ.pop("OPENAI_API_KEY", None)


def _task() -> Any:
    from tau2.domains.banking_knowledge.environment import get_tasks

    dev = set((ROOT / "evals/splits/tau_dev.txt").read_text().split())
    assert TASK in dev, "only dev tasks are used"
    return next(t for t in get_tasks() if t.id == TASK)


def _env(task: Any) -> Any:
    from tau2.domains.banking_knowledge.environment import get_environment
    from tau2.runner.build import _derive_read_log_allowlist

    env = get_environment(
        retrieval_variant="bm25", task=task, read_log_allowlist=_derive_read_log_allowlist(task)
    )
    init = task.initial_state
    env.set_state(
        initialization_data=init.initialization_data if init else None,
        initialization_actions=init.initialization_actions if init else None,
        message_history=[],
    )
    return env


def test_single_agent_completes_scripted_task(tmp_path: Path) -> None:
    task = _task()
    actions = list(task.evaluation_criteria.actions or [])
    assert actions and all(a.requestor == "assistant" for a in actions)
    assert [r.value for r in task.evaluation_criteria.reward_basis] == ["DB"]

    llm = ScriptedLLM(
        *[call((a.name, dict(a.arguments))) for a in actions], say("Your new account is open.")
    )
    session = single_agent_session("policy", settings=Settings(env_file=tmp_path / "none"), llm=llm)
    env = _env(task)
    agent = TellerTauAgent(env.get_tools(), env.get_policy(), steps=session)
    state = agent.get_init_state()
    msg, state = agent.generate_next_message(
        UserMessage(role="user", content="Hi, I'd like to open an account."), state
    )
    turns = 0
    while msg.is_tool_call():
        results = [env.get_response(tc) for tc in msg.tool_calls]
        assert not any(r.error for r in results), [r.content for r in results]
        back: Any = (
            results[0]
            if len(results) == 1
            else MultiToolMessage(role="tool", tool_messages=results)
        )
        msg, state = agent.generate_next_message(back, state)
        turns += 1
    assert msg.content == "Your new account is open." and msg.cost is not None

    reference = _env(task)
    for a in actions:
        reference.make_tool_call(a.name, requestor=a.requestor, **a.arguments)
    assert env.get_db_hash() == reference.get_db_hash(), (
        "reward 1: the database matches the reference"
    )
