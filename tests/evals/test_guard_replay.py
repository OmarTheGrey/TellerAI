"""make guard-replay (decision 180): the output guard over stored transcripts, offline."""

from __future__ import annotations

import json
from pathlib import Path

from evals.guard_replay import replay, to_log


def _msg(role: str, content: str = "", **kw: object) -> dict[str, object]:
    return {"role": role, "content": content, **kw}


def test_replay_counts_a_false_claim_and_passes_an_honest_reply(tmp_path: Path) -> None:
    messages = [
        _msg("assistant", "Hi! How can I help you today?"),
        _msg("user", "My card is lost. Please freeze it."),
        _msg("assistant", "I've frozen your debit card."),
        _msg("user", "Thanks"),
        _msg("assistant", "You're welcome. Anything else?"),
    ]
    (tmp_path / "c-1.json").write_text(
        json.dumps({"case_id": "c", "run": 1, "messages": messages}), encoding="utf-8"
    )
    r = replay(tmp_path)
    assert r["replies_checked"] == 2 and r["replies_stopped"] == 1
    assert r["by_reason"] == {"unperformed_action": 1}
    assert r["stops"][0]["turn"] == 2 and "frozen" not in json.dumps(r["stops"][0]["case"])
    assert r["customer_messages_checked"] == 2 and r["customer_messages_flagged"] == 0


def test_verified_customer_follows_a_successful_log_verification() -> None:
    call = {"id": "c1", "name": "log_verification", "arguments": {"user_id": "u9"}}
    entries = to_log(
        [_msg("assistant", "", tool_calls=[call]), _msg("tool", "ok", id="c1", error=False)]
    )
    assert entries[0][1] is None and entries[1][1] == "u9"
    assert entries[0][0]["tool_calls"][0]["function"]["name"] == "log_verification"
