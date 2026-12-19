"""`make escalate REASON=...` prints a full operator packet for every trigger."""

from __future__ import annotations

import json

import pytest

from scripts import escalate
from teller.core.escalation import LIMIT_KINDS, EscalationPacket


@pytest.mark.parametrize(
    "reason", ["attack", "customer_asks", "stuck", "tool_trouble", "low_confidence"]
)
def test_each_reason_prints_the_eight_parts(
    reason: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert escalate.main([reason]) == 0
    out = json.loads(capsys.readouterr().out)
    for part in EscalationPacket.model_fields:
        assert part in out, (reason, part)
    if reason == "stuck":
        assert out["reason"] in LIMIT_KINDS
    else:
        assert out["reason"] == {"attack": "gate_blocks"}.get(reason, reason)


def test_approval_waiting_reaches_the_operator(capsys: pytest.CaptureFixture[str]) -> None:
    assert escalate.main(["approval_waiting"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["web_event"]["reason"] == "approval_waiting"


def test_unknown_reason_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    assert escalate.main(["bored"]) == 2
