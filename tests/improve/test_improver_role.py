"""The improver's database role (plan 09 task 5; ops/sql/191_improver_role.sql): it writes lessons,
exemplars and releases, and is refused everything else. Runs on Postgres under `make test-db`;
skipped without it."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from tests.gate.pg import DSN_VAR

from ..pg_turns import take_turn


@pytest.fixture
def improver() -> Iterator[Any]:
    import os

    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(f"{DSN_VAR} not set: run make test-db for the Postgres cases")
    import psycopg

    from teller.memory.expiry import apply_migrations

    admin = psycopg.connect(dsn, autocommit=True)
    take_turn(admin)
    apply_migrations(admin)
    admin.execute("TRUNCATE app.lessons, app.exemplars, app.releases")
    conn = psycopg.connect(dsn, autocommit=True)
    conn.execute("SET ROLE teller_improver")
    try:
        yield conn
    finally:
        conn.close()
        admin.close()


ALLOWED = [
    "INSERT INTO app.lessons (id, request_type, applies_when, went_wrong, do_instead, doc_ids,"
    " source, case_id, created_at, last_used_at) VALUES ('l1', 'S2', 'a', 'b', 'c',"
    " ARRAY['doc_1'], 'improver', 'dev_x', now(), now())",
    "INSERT INTO app.exemplars (id, request_type, prompt_version, case_id, summary, steps,"
    " created_at) VALUES ('e1', 'S2', 'v004', 'dev_x', 's', '[]'::jsonb, now())",
    "INSERT INTO app.releases (version, baseline, stage, reason, started_at, stage_started_at,"
    " updated_at) VALUES ('v005', 'v004', '10%', 'r', 1, 1, 1)",
    "SELECT count(*) FROM app.release_outcomes",
]

REFUSED = [
    "INSERT INTO app.approvals (approval_id, thread_id, call_hash, rule_id, requested_at,"
    " expires_at) VALUES ('a', 't', 'h', 'R7', 1, 2)",
    "SELECT count(*) FROM app.audit_log",
    "INSERT INTO app.assignments (customer_id, version, assigned_at) VALUES ('c', 'v005', 1)",
    "INSERT INTO app.release_outcomes (version, customer_id, resolved, failed, escalated,"
    " wrongful, cost_usd, at) VALUES ('v', 'c', true, false, false, false, 0, 1)",
    "SELECT count(*) FROM app.customer_memory",
    "SELECT count(*) FROM bank_world",
    "UPDATE bank_world SET state = '{}'",
    "CREATE TABLE app.sneaky (x int)",
]


def test_improver_writes_lessons_exemplars_and_releases(improver: Any) -> None:
    for sql in ALLOWED:
        improver.execute(sql)


@pytest.mark.parametrize("sql", REFUSED)
def test_improver_refused_everything_else(improver: Any, sql: str) -> None:
    import psycopg

    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        improver.execute(sql)
