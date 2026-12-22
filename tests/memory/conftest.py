"""Fixtures for the memory stores. Rules that need no database run everywhere (`NoDB` fails if a
store touches it). Tests that need Postgres take `pg`, which `make memory-test` provides with a
throwaway server (TELLER_TEST_PG); without it they are skipped with that reason."""

from __future__ import annotations

import os
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import pytest

from ..pg_turns import take_turn


class NoDB:
    """A connection that must never be used: a refused write touches nothing."""

    def transaction(self) -> Any:
        raise AssertionError("the store touched the database")

    def cursor(self) -> Any:
        raise AssertionError("the store touched the database")


class Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


@dataclass
class PG:
    admin: Any
    app: Any
    improver: Any


def _connect(dsn: str, role: str | None) -> Any:
    import psycopg

    conn = psycopg.connect(dsn, autocommit=True, connect_timeout=5)
    if role:
        conn.execute(f"SET ROLE {role}")
    return conn


@pytest.fixture
def clock() -> Clock:
    """Starts at the real time: reads also respect the database's clock, which tests can't move."""
    return Clock(datetime.now(UTC))


@pytest.fixture
def pg() -> Iterator[PG]:
    dsn = os.environ.get("TELLER_TEST_PG")
    if not dsn:
        pytest.skip("needs Postgres: run make memory-test (a throwaway server, no host port)")
    from teller.memory.expiry import apply_migrations

    admin = _connect(dsn, None)
    take_turn(admin)
    apply_migrations(admin)
    admin.execute("TRUNCATE app.customer_memory, app.lessons, app.exemplars")
    app, improver = _connect(dsn, "teller_app"), _connect(dsn, "teller_improver")
    try:
        yield PG(admin, app, improver)
    finally:
        for c in (app, improver, admin):
            c.close()
