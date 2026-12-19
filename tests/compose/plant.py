# ruff: noqa: E501
"""Planted personal data, sent through every telemetry exit (run by tests/compose/redaction.sh in the
dev container, on the stack's network).

A scripted conversation runs through the benchmark host with the planted customer as the current
record. The planted values are then pushed deliberately into every place they could leak:
- a span attribute, an exception event and a span status
- a log line through the redacting filter
- a metric call that offers them as labels

The script prints the conversation's trace IDs. The shell script then searches Tempo, Loki and
Prometheus for the values, and the expected count is zero.
"""

from __future__ import annotations

import json
import logging
import os
import time
from typing import Any

from opentelemetry import metrics as otel_metrics
from opentelemetry import trace
from tau2.data_model.message import MultiToolMessage, UserMessage

from teller.config import Settings
from teller.core.session import Session
from teller.guards.redact import current_record
from teller.hosts import tau
from teller.hosts.tau import TellerTauAgent
from teller.llm import LiteLLMClient
from teller.telemetry import metrics, spans
from teller.telemetry.setup import init_telemetry, session_attrs

NAME, PHONE, EMAIL, ACCOUNT = (os.environ[k] for k in ("P_NAME", "P_PHONE", "P_EMAIL", "P_ACCOUNT"))


def main() -> None:
    from tau2.domains.banking_knowledge.environment import get_environment

    from tests.core.scripted import deps

    init_telemetry(None, endpoint=os.environ.get("OTEL_ENDPOINT", "http://lgtm:4318"))
    record = {"name": NAME, "phone_number": PHONE, "email": EMAIL, "account_id": ACCOUNT}
    replies: list[dict[str, Any]] = [
        {"choices": [{"message": {"content": None, "tool_calls": [{"id": "c1", "function": {
            "name": "get_current_time", "arguments": "{}"}}]}, "finish_reason": "tool_calls"}],
         "usage": {"prompt_tokens": 9, "completion_tokens": 2, "cost": 0.0001}},
        {"choices": [{"message": {"content": f"Thanks {NAME}, I see {ACCOUNT} and {EMAIL}."},
                      "finish_reason": "stop"}], "usage": {"prompt_tokens": 9, "completion_tokens": 9}},
    ]  # fmt: skip
    llm = LiteLLMClient(
        Settings(models={"single": "plant/model"}), completion=lambda **k: replies.pop(0)
    )
    tau.install_tool_tracing()
    env = get_environment(retrieval_variant="bm25")
    agent = TellerTauAgent(
        tools=[], domain_policy="p", steps=Session(deps(llm)), thread_prefix="plant"
    )
    state = agent.get_init_state()
    with session_attrs(model_mode="recorded", experiment_arm="plant"), current_record(record):
        msg, state = agent.generate_next_message(
            UserMessage(role="user", content=f"I am {NAME}, {EMAIL}, {PHONE}, account {ACCOUNT}"),
            state,
        )
        while msg.is_tool_call():
            res = [env.get_response(tc) for tc in msg.tool_calls]
            back: Any = (
                res[0] if len(res) == 1 else MultiToolMessage(role="tool", tool_messages=res)
            )
            msg, state = agent.generate_next_message(back, state)
        turn = spans.start_turn("plant-thread")
        with turn.attached():
            with spans.tool_span("get_user_information_by_id") as span:
                span.set_attribute("planted.args", json.dumps({"email": EMAIL, "name": NAME}))
                span.set_attribute("planted.url", f"http://bank/users?phone={PHONE}&acct={ACCOUNT}")
                try:
                    raise LookupError(f"no account {ACCOUNT} for {NAME} <{EMAIL}> {PHONE}")
                except LookupError as e:
                    span.record_exception(e)
            logging.getLogger("teller.plant").warning(
                "customer %s %s %s %s", NAME, EMAIL, PHONE, ACCOUNT
            )
            try:
                metrics.add(
                    "teller_escalations_total", 1, reason="plant", customer=EMAIL, full_name=NAME
                )
            except ValueError:
                pass
        turn.end("reply")
    time.sleep(1)
    trace.get_tracer_provider().force_flush()  # type: ignore[attr-defined]
    otel_metrics.get_meter_provider().force_flush()  # type: ignore[attr-defined]
    from opentelemetry._logs import get_logger_provider

    get_logger_provider().force_flush()  # type: ignore[attr-defined]
    print("plant: trace", turn.trace_id)


if __name__ == "__main__":
    main()
