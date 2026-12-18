"""Worlds survive a restart and a retried write returns the first result (contracts section 6)."""

from __future__ import annotations

import json
from typing import Any

import pytest

from mcp_server.faults import FaultBook
from mcp_server.worlds import IdempotencyConflict, MemoryBackend, WorldNotFound, WorldStore

EMAIL = {"user_id": "123", "new_email": "first@example.com"}


def test_state_survives_reload_from_backend() -> None:
    backend = MemoryBackend()
    store = WorldStore(backend)
    h0 = store.create("w")
    store.execute(
        "w",
        "unlock_discoverable_agent_tool",
        {"agent_tool_name": "get_bank_account_transactions_9173"},
    )
    store.execute("w", "change_user_email", EMAIL)
    h1 = store.hash("w")
    assert h1 != h0
    restarted = WorldStore(backend)  # a new process on the same database
    assert restarted.hash("w") == h1
    out = restarted.execute(
        "w",
        "call_discoverable_agent_tool",
        {
            "agent_tool_name": "get_bank_account_transactions_9173",
            "arguments": json.dumps({"account_id": "01"}),
        },
    )
    assert "has not been unlocked" not in out.text, "the unlock survived the restart"


def test_retried_write_returns_first_result_without_running_again() -> None:
    store = WorldStore()
    store.create("w")
    first = store.execute("w", "change_user_email", EMAIL, idempotency_key="k1")
    h1 = store.hash("w")
    again = store.execute("w", "change_user_email", EMAIL, idempotency_key="k1")
    assert again.replayed and again.text == first.text
    assert store.hash("w") == h1
    store.forget("w")
    assert store.execute("w", "change_user_email", EMAIL, idempotency_key="k1").replayed
    with pytest.raises(IdempotencyConflict):
        store.execute(
            "w",
            "change_user_email",
            {**EMAIL, "new_email": "other@example.com"},
            idempotency_key="k1",
        )


def test_failed_save_leaves_memory_matching_backend() -> None:
    class Flaky(MemoryBackend):
        fail = False

        def save(self, world_id: str, state: dict[str, Any], idem: Any) -> None:
            if self.fail:
                raise OSError("database went away")
            super().save(world_id, state, idem)

    backend = Flaky()
    store = WorldStore(backend)
    h0 = store.create("w")
    backend.fail = True
    with pytest.raises(OSError):
        store.execute("w", "change_user_email", EMAIL)
    backend.fail = False
    assert store.hash("w") == h0


def test_seed_merges_like_agent_data_and_missing_world() -> None:
    store = WorldStore()
    h = store.create("seeded", {"users": {"data": {"123": {"email": "seed@example.com"}}}})
    assert store.dump("seeded")["users"]["data"]["123"]["email"] == "seed@example.com"
    assert h != WorldStore().create("plain")
    with pytest.raises(WorldNotFound):
        store.hash("nope")


def test_fault_book_counts_hits() -> None:
    f = FaultBook()
    f.set("freeze_debit_card_3892", "timeout")
    assert f.match("call_discoverable_agent_tool", "freeze_debit_card_3892") == (
        "freeze_debit_card_3892",
        "timeout",
    )
    assert f.snapshot()["freeze_debit_card_3892"]["hits"] == 1
    with pytest.raises(ValueError):
        f.set("x", "explode")
    f.clear()
    assert f.match("freeze_debit_card_3892") is None
