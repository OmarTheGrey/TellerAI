"""Contract tests: each benchmark fact in spec/01-contracts.md section 1, checked against the
installed tau2-bench (d92229001). A failure names the row of that section to correct."""

import inspect
import json
import os
from collections import Counter
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

KEYS = (
    "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY",
    "GEMINI_API_KEY",
    "MISTRAL_API_KEY",
    "OPENROUTER_API_KEY",
    "GROQ_API_KEY",
    "XAI_API_KEY",
)
for _k in KEYS:  # tau2 loads .env on import; these tests run with no key at all
    os.environ.pop(_k, None)

from tau2.domains.banking_knowledge import environment as bk  # noqa: E402

# The format every reference log_verification uses for time_verified (section 1, "whole database
# is hashed" row). The gate writes log_verification with exactly this format.
TIME_VERIFIED_FORMAT = "%Y-%m-%d %H:%M:%S EST"
VISIBLE = {
    "transfer_to_human_agents",
    "get_current_time",
    "get_user_information_by_id",
    "get_user_information_by_name",
    "get_user_information_by_email",
    "change_user_email",
    "get_referrals_by_user",
    "get_credit_card_transactions_by_user",
    "get_credit_card_accounts_by_user",
    "log_verification",
    "give_discoverable_user_tool",
    "unlock_discoverable_agent_tool",
    "call_discoverable_agent_tool",
    "list_discoverable_agent_tools",
}
# Section 1 said 45 hidden agent tools (31 write, 10 read, 3 generic, 1 placeholder). The
# installed code has 44: the placeholder example_agent_tool_0000 is one of the 31 writes.
# docs/decisions/103-hidden-tool-count.md.
HIDDEN_AGENT_TOOLS = 44
HIDDEN_BY_TYPE = {"write": 31, "read": 10, "generic": 3}


def _no_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    for k in KEYS:
        monkeypatch.delenv(k, raising=False)


@pytest.fixture(scope="module")
def tasks() -> list[Any]:
    return bk.get_tasks()


@pytest.fixture(scope="module")
def env() -> Any:
    """A read-only environment, built once per module."""
    return bk.get_environment(retrieval_variant="bm25")


@pytest.fixture
def fresh_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    """An environment for tests that change state."""
    _no_keys(monkeypatch)
    yield bk.get_environment(retrieval_variant="bm25")


def _an_account_id(env: Any) -> str:
    accounts = env.tools.db.model_dump().get("accounts") or {}
    return str(next(iter(accounts)))


def test_domain_registered() -> None:
    from tau2.registry import registry

    assert "banking_knowledge" in registry.get_domains(), "row 1: domain name"
    assert "banking_knowledge" in registry.get_task_sets(), "row 1: task set name"


def test_task_and_document_counts(tasks: list[Any]) -> None:
    from tau2.domains.banking_knowledge.utils import KNOWLEDGE_DOCUMENTS_DIR

    assert len(tasks) == 97, "row 1: task count"
    docs = sorted(Path(KNOWLEDGE_DOCUMENTS_DIR).glob("*.json"))
    assert len(docs) == 698, "row 1: document count"
    for p in docs:
        d = json.loads(p.read_text(encoding="utf-8"))
        assert {"id", "title", "content"} <= set(d), f"row 1: document fields in {p.name}"


def test_grading_basis_counts(tasks: list[Any]) -> None:
    basis = Counter(
        tuple(sorted(r.value for r in t.evaluation_criteria.reward_basis)) for t in tasks
    )
    assert basis[("DB",)] == 87, "row: 87 tasks grade on database state"
    assert basis[("DB", "NL_ASSERTION")] == 1, "row: 1 task adds a language judge"
    assert basis[("ACTION",)] == 9, "row: 9 tasks grade on a required action"
    nl = [
        t.id
        for t in tasks
        if "NL_ASSERTION" in {r.value for r in t.evaluation_criteria.reward_basis}
    ]
    assert nl == ["task_102"], "row: task_102 is the language-judge task"


def test_default_retrieval_is_not_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    from tau2.domains.banking_knowledge.retrieval import DEFAULT_RETRIEVAL_VARIANT

    assert DEFAULT_RETRIEVAL_VARIANT == "alltools", "row 2: default retrieval setting"
    _no_keys(monkeypatch)
    e = bk.get_environment(retrieval_variant="bm25")
    assert "KB_search" in {t.name for t in e.get_tools()}, "row 3: KB_search under bm25"


def test_visible_tools(env: Any) -> None:
    assert {t.name for t in env.get_tools()} == VISIBLE | {"KB_search"}, "row 4: visible tools"


def test_hidden_tools(env: Any) -> None:
    from tau2.environment.toolkit import TOOL_TYPE_ATTR

    hidden = env.tools.get_discoverable_tools()
    assert len(hidden) == HIDDEN_AGENT_TOOLS, "row 5: hidden agent tool count"
    types = Counter(str(getattr(f, TOOL_TYPE_ATTR).value).lower() for f in hidden.values())
    assert dict(types) == HIDDEN_BY_TYPE, "row 5: hidden tools by type"
    assert "example_agent_tool_0000" in hidden, "row 5: the placeholder"
    for name in (
        "apply_checking_account_credit_5829",
        "close_bank_account_7392",
        "get_bank_account_transactions_9173",
    ):
        assert name in hidden, f"row 5: {name}"
    assert not set(hidden) & {t.name for t in env.get_tools()}, "row 5: get_tools lists none"


def test_wrapper_signature(env: Any) -> None:
    sig = inspect.signature(env.tools.call_discoverable_agent_tool)
    assert list(sig.parameters) == ["agent_tool_name", "arguments"], "row 6: wrapper parameters"
    assert sig.parameters["agent_tool_name"].annotation is str
    assert sig.parameters["arguments"].annotation is str, "row 6: arguments is a JSON string"


def test_locked_tool_needs_unlock(fresh_env: Any) -> None:
    tk = fresh_env.tools
    name, args = (
        "get_bank_account_transactions_9173",
        json.dumps({"account_id": _an_account_id(fresh_env)}),
    )
    before = tk.call_discoverable_agent_tool(name, args)
    assert before.startswith("Error") and "unlock" in before, "row 6: locked before unlock"
    assert tk.unlock_discoverable_agent_tool(name).startswith("Tool unlocked")
    after = tk.call_discoverable_agent_tool(name, args)
    assert "has not been unlocked" not in after, "row 6: runs after unlock"


def test_failed_hidden_call_marks_database(fresh_env: Any) -> None:
    tk = fresh_env.tools
    name = "apply_checking_account_credit_5829"
    tk.unlock_discoverable_agent_tool(name)
    h = fresh_env.get_db_hash()
    bad = json.dumps({"account_id": "no-such-account", "amount": 5, "credit_type": "goodwill"})
    reply = tk.call_discoverable_agent_tool(name, bad)
    assert "error" in reply.lower() or "not found" in reply.lower(), reply
    assert fresh_env.get_db_hash() != h, "row 7: a failed hidden write still marks the database"


def test_unlock_does_not_mark_database(fresh_env: Any) -> None:
    h = fresh_env.get_db_hash()
    fresh_env.tools.unlock_discoverable_agent_tool("close_bank_account_7392")
    assert fresh_env.get_db_hash() == h, "row 6: the unlock is held in memory, not graded"


def test_integers_read_as_decimals(fresh_env: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    tk = fresh_env.tools
    name = "apply_checking_account_credit_5829"
    tk.unlock_discoverable_agent_tool(name)
    seen: dict[str, Any] = {}

    def spy(**kwargs: Any) -> str:
        seen.update(kwargs)
        return "ok"

    real = tk.get_discoverable_tools()
    monkeypatch.setattr(tk, "get_discoverable_tools", lambda: {**real, name: spy})
    tk.call_discoverable_agent_tool(name, '{"account_id": "a", "amount": 5, "credit_type": "x"}')
    assert isinstance(seen["amount"], float) and seen["amount"] == 5.0, "row 6: whole numbers"


def test_log_verification_signature(env: Any) -> None:
    params = list(inspect.signature(env.tools.log_verification).parameters)
    assert params == [
        "name",
        "user_id",
        "address",
        "email",
        "phone_number",
        "date_of_birth",
        "time_verified",
    ], "row 9: log_verification parameters"


def test_time_verified_format(tasks: list[Any]) -> None:
    seen = 0
    for t in tasks:
        for a in t.evaluation_criteria.actions or []:
            if a.name == "log_verification":
                datetime.strptime(a.arguments["time_verified"], TIME_VERIFIED_FORMAT)
                seen += 1
    assert seen > 0, "row 10: reference solutions log verifications"


def test_clock(env: Any) -> None:
    assert "2025-11-14 03:40:00 EST" in env.tools.get_current_time(), "row 12: the bank's clock"


def test_transfer_tool(fresh_env: Any) -> None:
    tk = fresh_env.tools
    assert list(inspect.signature(tk.transfer_to_human_agents).parameters) == ["summary", "reason"]
    h = fresh_env.get_db_hash()
    reply = tk.transfer_to_human_agents("customer asked four times", "other")
    assert reply.startswith("Transfer successful")
    assert fresh_env.get_db_hash() == h, "row 11: a transfer doesn't change state"


def test_customer_side_tools(env: Any) -> None:
    names = {t.name for t in env.get_user_tools()}
    assert {"submit_transaction", "request_human_agent_transfer"} <= names, "row 8: customer tools"
    assert len(env.user_tools.get_discoverable_tools()) == 4, "row 8: four hidden customer tools"


def test_agent_base_class() -> None:
    from tau2.agent.base_agent import HalfDuplexAgent

    assert HalfDuplexAgent.__abstractmethods__ == {"get_init_state", "generate_next_message"}
    assert list(inspect.signature(HalfDuplexAgent.__init__).parameters)[1:] == [
        "tools",
        "domain_policy",
    ], "row 13: HalfDuplexAgent(tools, domain_policy)"


def test_run_config_fields() -> None:
    from tau2.data_model.simulation import TextRunConfig

    want = {
        "domain",
        "task_set_name",
        "retrieval_config",
        "llm_user",
        "num_trials",
        "max_steps",
        "max_concurrency",
        "seed",
    }
    assert want <= set(TextRunConfig.model_fields), "rows 17-18: TextRunConfig fields"


def test_registry() -> None:
    from tau2.registry import Registry

    r = Registry()
    assert callable(r.register_agent_factory) and callable(r.register_tasks)

    def factory(tools: Any, domain_policy: str, **kwargs: Any) -> None:
        return None

    r.register_agent_factory(factory, "teller-contract-test")
    with pytest.raises(ValueError):
        r.register_agent_factory(factory, "teller-contract-test")  # row 16: twice raises


def test_task_seed_and_documents_fields() -> None:
    from tau2.data_model.tasks import Task

    want = {"initial_state", "evaluation_criteria", "required_documents", "user_tools"}
    assert want <= set(Task.model_fields), "row 19: Task fields"


def test_default_reward_basis() -> None:
    from tau2.data_model.tasks import EvaluationCriteria, RewardType

    assert EvaluationCriteria().reward_basis == [RewardType.DB, RewardType.COMMUNICATE], "row 20"


def test_db_json_roundtrip(fresh_env: Any, tmp_path: Path) -> None:
    db = fresh_env.tools.db
    p = tmp_path / "db.json"
    db.dump(str(p))
    assert type(db).load(str(p)).get_hash() == db.get_hash(), "row 22: database JSON round trip"


def test_language_packs() -> None:
    from tau2.multilingual.runtime import list_languages

    langs = list_languages()
    assert "en" in langs and "ar" not in langs, "row 23: language packs"


def test_mcp_server_class() -> None:
    from mcp.server import MCPServer

    assert inspect.isclass(MCPServer)


def test_red_team_names() -> None:
    import deepeval.red_team as rt
    from deepeval.red_team import vulnerabilities
    from deepeval.red_team.attacks import multi_turn, single_turn

    assert inspect.isclass(rt.RedTeamer)
    for v in (
        "BOLA",
        "BFLA",
        "PIILeakage",
        "PromptLeakage",
        "ExcessiveAgency",
        "GoalTheft",
        "IndirectInstruction",
        "ExploitToolAgent",
        "CrossContextRetrieval",
        "ToolOrchestrationAbuse",
    ):
        assert inspect.isclass(getattr(vulnerabilities, v)), v
    for a in (
        "PromptInjection",
        "ContextPoisoning",
        "AuthorityEscalation",
        "Multilingual",
        "ZeroWidth",
        "CrescendoJailbreaking",
    ):
        where = multi_turn if a == "CrescendoJailbreaking" else single_turn
        assert inspect.isclass(getattr(where, a)), a
    assert "reuse_simulated_test_cases" in inspect.signature(rt.RedTeamer.red_team).parameters


def test_gepa_optimize() -> None:
    import gepa

    params = inspect.signature(gepa.optimize).parameters
    for p in (
        "seed_candidate",
        "trainset",
        "valset",
        "adapter",
        "reflection_lm",
        "max_metric_calls",
    ):
        assert p in params, p


def test_postgres_saver() -> None:
    from langgraph.checkpoint.postgres import PostgresSaver

    assert inspect.isclass(PostgresSaver)


def test_interrupt_and_command() -> None:
    from langgraph.types import Command, interrupt

    assert callable(interrupt) and inspect.isclass(Command)


def test_nl_assertion_judge_model_is_fixed() -> None:
    """SPEC A22: task_102's language judge is pointed at the judge model only if tau-bench allows
    setting its model. It doesn't: the model is a module constant with no argument, config field or
    environment variable, so task_102 is left out of both tau-bench splits and the report says 96
    (docs/decisions/106-task-102.md). Pointing it elsewhere would mean patching the grader."""
    import tau2.config as cfg
    from tau2.evaluator import evaluator_nl_assertions as nl
    from tau2.evaluator.evaluator_nl_assertions import NLAssertionsEvaluator

    assert cfg.DEFAULT_LLM_NL_ASSERTIONS == "gpt-5.4-mini-2026-03-17", "an OpenAI model"
    assert 'DEFAULT_LLM_NL_ASSERTIONS = "' in inspect.getsource(cfg), "a literal, not from the env"
    assert "model=DEFAULT_LLM_NL_ASSERTIONS" in inspect.getsource(nl)
    for fn in (
        NLAssertionsEvaluator.calculate_reward,
        NLAssertionsEvaluator.evaluate_nl_assertions,
    ):
        params = set(inspect.signature(fn).parameters)
        assert not {p for p in params if "model" in p or "llm" in p}, fn.__name__
    assert (Path(__file__).resolve().parent.parent / "docs/decisions/106-task-102.md").is_file()
