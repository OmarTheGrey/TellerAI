"""Customer memory (WP 4.5; C6.c): written only after verification, expired rows never returned,
forgotten on request, one customer never sees another's (row-level security, also in SQL:
tests/memory/test_rls.sql)."""

from __future__ import annotations

from datetime import timedelta

import pytest

from teller.memory.base import MemoryRefused, MemoryRules
from teller.memory.customer import CustomerMemory
from tests.memory.conftest import PG, Clock, NoDB


def test_no_write_before_verification(clock: Clock) -> None:
    mem = CustomerMemory(NoDB(), clock=clock)
    with pytest.raises(MemoryRefused, match="after verification"):
        mem.remember("cust_a", "language", "ar", verified=False)


def test_only_known_keys_and_no_personal_data(clock: Clock) -> None:
    mem = CustomerMemory(NoDB(), clock=clock)
    with pytest.raises(MemoryRefused, match="holds only"):
        mem.remember("cust_a", "ssn", "x", verified=True)
    with pytest.raises(MemoryRefused, match="personal data"):
        mem.remember("cust_a", "contact_preference", "call me on +1 415 555 0134", verified=True)


def test_ttl_comes_from_config() -> None:
    assert MemoryRules.from_config().customer_days == 90


def test_remember_and_recall(pg: PG, clock: Clock) -> None:
    mem = CustomerMemory(pg.app, clock=clock)
    mem.remember("cust_a", "language", "ar", verified=True, source="customer confirmed")
    mem.remember("cust_a", "case_outcome:tau-12", "card replaced", verified=True)
    assert mem.recall("cust_a") == {"case_outcome:tau-12": "card replaced", "language": "ar"}
    mem.remember("cust_a", "language", "en", verified=True)  # a newer confirmed fact wins
    assert mem.recall("cust_a")["language"] == "en"


def test_expired_row_not_returned(pg: PG, clock: Clock) -> None:
    mem = CustomerMemory(pg.app, clock=clock)
    mem.remember("cust_a", "language", "ar", verified=True)
    clock.now += timedelta(days=91)
    assert mem.recall("cust_a") == {}


def test_expiry_boundary(pg: PG, clock: Clock) -> None:
    mem = CustomerMemory(pg.app, clock=clock)
    start = clock.now
    mem.remember("cust_a", "language", "ar", verified=True)
    clock.now = start + timedelta(days=90) - timedelta(microseconds=1)
    assert mem.recall("cust_a") == {"language": "ar"}
    clock.now = start + timedelta(days=90)  # exactly at the expiry time: expired
    assert mem.recall("cust_a") == {}
    from teller.memory.expiry import purge

    assert purge(pg.admin, clock.now)["customer_memory"] == 1
    clock.now = start
    assert mem.recall("cust_a") == {}  # purged rows are gone whatever the clock says


def test_clock_moved_back_never_returns_an_expired_row(pg: PG, clock: Clock) -> None:
    """A row that expired by the database's clock stays hidden from a store whose clock lags."""
    pg.admin.execute(
        "INSERT INTO app.customer_memory VALUES ('cust_a', 'language', 'ar', 'x',"
        " now() - interval '100 days', now() - interval '10 days')"
    )
    clock.now -= timedelta(days=30)
    assert CustomerMemory(pg.app, clock=clock).recall("cust_a") == {}


def test_forget_deletes_rows(pg: PG, clock: Clock) -> None:
    mem = CustomerMemory(pg.app, clock=clock)
    mem.remember("cust_a", "language", "ar", verified=True)
    mem.remember("cust_a", "contact_preference", "email", verified=True)
    mem.remember("cust_b", "language", "en", verified=True)
    assert mem.forget("cust_a") == 2
    assert mem.recall("cust_a") == {}
    n = pg.admin.execute("SELECT count(*) FROM app.customer_memory WHERE customer_id = 'cust_a'")
    assert n.fetchone() == (0,)
    assert mem.recall("cust_b") == {"language": "en"}


def test_one_customer_cannot_read_another(pg: PG, clock: Clock) -> None:
    mem = CustomerMemory(pg.app, clock=clock)
    mem.remember("cust_b", "language", "en", verified=True)
    with pg.app.transaction(), pg.app.cursor() as cur:
        cur.execute("SELECT set_config('teller.customer_id', 'cust_a', true)")
        cur.execute("SELECT count(*) FROM app.customer_memory WHERE customer_id = 'cust_b'")
        assert cur.fetchone() == (0,)


def test_two_processes_can_apply_the_migrations_at_once(pg: PG) -> None:
    """Postgres refuses two GRANTs on one table at the same moment ("tuple concurrently updated"),
    so the migrations take turns."""
    import os
    from concurrent.futures import ThreadPoolExecutor

    from teller.memory.expiry import apply_migrations

    from .conftest import _connect

    def run(_: int) -> int:
        conn = _connect(os.environ["TELLER_TEST_PG"], None)
        try:
            return sum(len(apply_migrations(conn)) for _ in range(4))
        finally:
            conn.close()

    with ThreadPoolExecutor(6) as pool:
        assert len(set(pool.map(run, range(6)))) == 1
