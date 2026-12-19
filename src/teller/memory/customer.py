"""Customer memory (HANDOFF "Memory and retrieval"; WP 4.5).

Holds a customer's language, contact preference and past case outcomes. Written only after
verification, from confirmed facts; kept 90 days (`limits.yaml` `memory.customer_days`) or until
the customer asks to be forgotten. Every statement runs inside a transaction that first sets
`teller.customer_id` to the customer it concerns, and the table's row-level security
(`ops/sql/003_memory.sql`) limits the statement to that customer's rows; the connection signs in as
`teller_app`, which can't bypass it. Reads never return a row at or past its expiry time, by the
later of the store's clock (which tests replace) and the database's clock.
"""

from __future__ import annotations

import re
from datetime import timedelta
from typing import Any

from teller.memory.base import Clock, MemoryRefused, MemoryRules, personal_data, utcnow

KEYS = ("language", "contact_preference")
_OUTCOME = re.compile(r"^case_outcome:[A-Za-z0-9_.:-]+$")


def _check_key(key: str) -> None:
    if key not in KEYS and not _OUTCOME.match(key):
        raise MemoryRefused(
            f"{key!r}: customer memory holds only language, contact_preference and "
            "case_outcome:<case>"
        )


class CustomerMemory:
    def __init__(self, conn: Any, *, clock: Clock = utcnow, rules: MemoryRules | None = None):
        self.conn = conn
        self.clock = clock
        self.rules = rules or MemoryRules.from_config()

    def _as(self, cur: Any, customer_id: str) -> None:
        cur.execute("SELECT set_config('teller.customer_id', %s, true)", (customer_id,))

    def remember(
        self, customer_id: str, key: str, value: str, *, verified: bool, source: str = "confirmed"
    ) -> None:
        """Store one confirmed fact about a verified customer. Refused before verification."""
        if not verified:
            raise MemoryRefused("customer memory is written only after verification")
        if not customer_id:
            raise MemoryRefused("customer memory needs the verified customer's ID")
        _check_key(key)
        if not value.strip() or len(value) > 500:
            raise MemoryRefused(f"{key}: a remembered value is 1 to 500 characters")
        if personal_data(value):
            raise MemoryRefused(f"{key}: the value holds personal data, which memory never keeps")
        now = self.clock()
        expires = now + timedelta(days=self.rules.customer_days)
        with self.conn.transaction(), self.conn.cursor() as cur:
            self._as(cur, customer_id)
            cur.execute(
                "INSERT INTO app.customer_memory (customer_id, key, value, source, created_at,"
                " expires_at) VALUES (%s, %s, %s, %s, %s, %s)"
                " ON CONFLICT (customer_id, key) DO UPDATE SET value = EXCLUDED.value,"
                " source = EXCLUDED.source, created_at = EXCLUDED.created_at,"
                " expires_at = EXCLUDED.expires_at",
                (customer_id, key, value, source, now, expires),
            )

    def recall(self, customer_id: str) -> dict[str, str]:
        """The customer's unexpired memory, by key."""
        with self.conn.transaction(), self.conn.cursor() as cur:
            self._as(cur, customer_id)
            # The later of the store's clock and the database's: a clock moved back can't bring
            # an expired row back.
            cur.execute(
                "SELECT key, value FROM app.customer_memory"
                " WHERE customer_id = %s AND expires_at > greatest(%s, now()) ORDER BY key",
                (customer_id, self.clock()),
            )
            return {str(k): str(v) for k, v in cur.fetchall()}

    def forget(self, customer_id: str) -> int:
        """Delete every row for the customer, on their request. Returns how many."""
        with self.conn.transaction(), self.conn.cursor() as cur:
            self._as(cur, customer_id)
            cur.execute("DELETE FROM app.customer_memory WHERE customer_id = %s", (customer_id,))
            return int(cur.rowcount or 0)
