"""One test at a time in the shared test database. The suite runs in parallel, and these tests
apply the same migrations and empty the same tables, so two at once can fail each other."""

from __future__ import annotations

from typing import Any

TEST_DB_LOCK = 21802


def take_turn(conn: Any) -> None:
    """Hold the test database until `conn` closes."""
    conn.execute("SET lock_timeout = '120s'")
    conn.execute("SELECT pg_advisory_lock(%s)", (TEST_DB_LOCK,))
    conn.execute("SET lock_timeout = 0")
    if not conn.autocommit:
        conn.commit()
