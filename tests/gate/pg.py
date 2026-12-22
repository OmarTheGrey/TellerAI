"""The throwaway Postgres for approval and audit tests. `make test-db` starts one container with no
host port and sets TELLER_TEST_PG_DSN; without it the Postgres cases are skipped."""

from __future__ import annotations

import os
from collections.abc import Iterator
from typing import Any

import pytest

from ..pg_turns import take_turn

DSN_VAR = "TELLER_TEST_PG_DSN"


def pg_conn(sql_files: tuple[str, ...], tables: tuple[str, ...]) -> Iterator[Any]:
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(f"{DSN_VAR} not set: run make test-db for the Postgres cases")
    import psycopg

    from teller.gate.approvals import apply_sql

    conn = psycopg.connect(dsn)
    take_turn(conn)
    apply_sql(conn, sql_files)
    with conn.cursor() as cur:
        for t in tables:
            cur.execute(f"TRUNCATE {t}")
    conn.commit()
    try:
        yield conn
    finally:
        conn.close()
