"""The nightly expiry job and the migration helper (contracts section 8).

`purge(conn, at)` calls `app.purge_expired`, which deletes customer memory at or past its expiry,
lessons unused for 60 days and conversation checkpoints older than 30 days. Reads filter on expiry
anyway, so a late job never lets an expired row through. `apply_migrations(conn)` runs
`ops/sql/*.sql` in order; each file is safe to run again. Two processes that start together take
turns, because Postgres refuses two GRANTs on one table at the same moment.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from teller.memory.base import MemoryRules

MIGRATIONS_LOCK = 21801  # an advisory lock's key: any number nothing else uses
SQL_DIR = Path(__file__).resolve().parents[3] / "ops" / "sql"


def apply_migrations(conn: Any, folder: Path = SQL_DIR) -> list[str]:
    done = []
    for p in sorted(folder.glob("*.sql")):
        with conn.transaction(), conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(%s)", (MIGRATIONS_LOCK,))
            cur.execute(p.read_text(encoding="utf-8"))
        done.append(p.name)
    return done


def purge(conn: Any, at: datetime, rules: MemoryRules | None = None) -> dict[str, int]:
    rules = rules or MemoryRules.from_config()
    with conn.transaction(), conn.cursor() as cur:
        cur.execute(
            "SELECT kind, deleted FROM app.purge_expired(%s, %s, %s)",
            (at, rules.lesson_idle_days, rules.conversation_days),
        )
        return {str(k): int(n) for k, n in cur.fetchall()}
