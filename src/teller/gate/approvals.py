"""Approvals (contracts section 7; HANDOFF "Approvals and audit").

An approval covers one exact call, by its hash (the inner tool, every argument and the customer),
once, and expires after `gate.approval_expiry_s` (5 minutes). The core asks for it, an operator
decides it, and the core's approve node consumes it right after the answer arrives: `consume`
succeeds once for a granted, unexpired, unused approval with that thread and call hash, and never
again.

Rows live in Postgres (`ops/sql/060_approvals.sql`, table `app.approvals`) when the store is given a
connection, and in memory otherwise (tests, the benchmark host). Times come from the store's clock,
which tests replace; they are epoch seconds in both backends.
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any, Literal

from teller.gate.policy import gate_settings

SQL_DIR = Path(__file__).resolve().parents[3] / "ops" / "sql"
Status = Literal["pending", "granted", "declined", "expired", "consumed"]
COLUMNS = (
    "approval_id, thread_id, call_hash, rule_id, evidence, requested_at, expires_at, status, "
    "decided_by, decided_at, consumed_at"
)


_CONSUME = f"""
UPDATE app.approvals SET status = 'consumed', consumed_at = %s
WHERE approval_id = (
    SELECT approval_id FROM app.approvals
    WHERE thread_id = %s AND call_hash = %s AND status = 'granted' AND expires_at > %s
    ORDER BY requested_at LIMIT 1 FOR UPDATE SKIP LOCKED)
RETURNING {COLUMNS}
"""


class ApprovalError(ValueError):
    """An approval that can't be decided: unknown, already decided, or expired."""


@dataclass(frozen=True)
class Approval:
    approval_id: str
    thread_id: str
    call_hash: str
    rule_id: str
    evidence: list[Any] = field(default_factory=list)
    requested_at: float = 0.0
    expires_at: float = 0.0
    status: Status = "pending"
    decided_by: str | None = None
    decided_at: float | None = None
    consumed_at: float | None = None


def apply_sql(conn: Any, names: tuple[str, ...] = ("060_approvals.sql",)) -> None:
    """Apply plain SQL migrations from ops/sql (safe to run again)."""
    with conn.cursor() as cur:
        for name in names:
            cur.execute((SQL_DIR / name).read_text(encoding="utf-8"))
    conn.commit()


def _row(r: Any) -> Approval:
    ev = r[4]
    return Approval(
        approval_id=r[0], thread_id=r[1], call_hash=r[2], rule_id=r[3],
        evidence=ev if isinstance(ev, list) else json.loads(ev or "[]"),
        requested_at=float(r[5]), expires_at=float(r[6]), status=r[7], decided_by=r[8],
        decided_at=None if r[9] is None else float(r[9]),
        consumed_at=None if r[10] is None else float(r[10]),
    )  # fmt: skip


class ApprovalStore:
    def __init__(
        self,
        conn: Any = None,
        *,
        clock: Callable[[], float] = time.time,
        expiry_s: float | None = None,
        on_event: Callable[[str, Approval], None] | None = None,
    ) -> None:
        self.conn = conn
        self.clock = clock
        self.expiry_s = float(
            expiry_s if expiry_s is not None else gate_settings()["approval_expiry_s"]
        )
        self.on_event = on_event  # (event, approval): the audit log listens here
        self._rows: dict[str, Approval] = {}
        self._lock = threading.Lock()

    def _emit(self, event: str, a: Approval) -> Approval:
        if self.on_event is not None:
            self.on_event(event, a)
        return a

    # -- the four operations ------------------------------------------------------------------

    def request(
        self, thread_id: str, call_hash: str, rule_id: str, evidence: list[Any] | None = None
    ) -> Approval:
        now = self.clock()
        a = Approval(
            approval_id=uuid.uuid4().hex,
            thread_id=thread_id,
            call_hash=call_hash,
            rule_id=rule_id,
            evidence=list(evidence or []),
            requested_at=now,
            expires_at=now + self.expiry_s,
        )
        if self.conn is None:
            with self._lock:
                self._rows[a.approval_id] = a
        else:
            with self.conn.cursor() as cur:
                cur.execute(
                    f"INSERT INTO app.approvals ({COLUMNS}) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (a.approval_id, a.thread_id, a.call_hash, a.rule_id, json.dumps(a.evidence),
                     a.requested_at, a.expires_at, a.status, None, None, None),
                )  # fmt: skip
            self.conn.commit()
        return self._emit("approval_requested", a)

    def decide(self, approval_id: str, granted: bool, actor: str) -> Approval:
        """Grant or decline a pending approval. Refused when it is unknown, decided or expired."""
        now = self.clock()
        status: Status = "granted" if granted else "declined"
        if self.conn is None:
            with self._lock:
                a = self._rows.get(approval_id)
                self._check_decidable(a, approval_id, now)
                assert a is not None
                if now >= a.expires_at:
                    self._rows[approval_id] = replace(a, status="expired")
                    raise ApprovalError(f"approval {approval_id} expired")
                a = replace(a, status=status, decided_by=actor, decided_at=now)
                self._rows[approval_id] = a
            return self._emit(f"approval_{status}", a)
        with self.conn.cursor() as cur:
            cur.execute(
                "UPDATE app.approvals SET status = %s, decided_by = %s, decided_at = %s "
                "WHERE approval_id = %s AND status = 'pending' AND expires_at > %s "
                f"RETURNING {COLUMNS}",
                (status, actor, now, approval_id, now),
            )
            got = cur.fetchone()
            if got is None:
                cur.execute(
                    f"SELECT {COLUMNS} FROM app.approvals WHERE approval_id = %s", (approval_id,)
                )
                old = cur.fetchone()
                self.conn.commit()
                self._check_decidable(_row(old) if old else None, approval_id, now)
                raise ApprovalError(f"approval {approval_id} expired")
        self.conn.commit()
        return self._emit(f"approval_{status}", _row(got))

    @staticmethod
    def _check_decidable(a: Approval | None, approval_id: str, now: float) -> None:
        if a is None:
            raise ApprovalError(f"no approval {approval_id}")
        if a.status != "pending":
            raise ApprovalError(f"approval {approval_id} is already {a.status}")
        if now >= a.expires_at:
            raise ApprovalError(f"approval {approval_id} expired")

    def consume(self, thread_id: str, call_hash: str) -> bool:
        """Use a granted, unexpired, unused approval for exactly this call, once."""
        now = self.clock()
        if self.conn is None:
            with self._lock:
                for aid, a in self._rows.items():
                    if (
                        a.thread_id == thread_id
                        and a.call_hash == call_hash
                        and a.status == "granted"
                        and now < a.expires_at
                    ):
                        self._rows[aid] = used = replace(a, status="consumed", consumed_at=now)
                        break
                else:
                    return False
            self._emit("approval_consumed", used)
            return True
        with self.conn.cursor() as cur:
            cur.execute(_CONSUME, (now, thread_id, call_hash, now))
            got = cur.fetchone()
        self.conn.commit()
        if got is None:
            return False
        self._emit("approval_consumed", _row(got))
        return True

    def expire(self, now: float | None = None) -> list[Approval]:
        """Mark every pending or granted-but-unused approval past its expiry as expired."""
        now = self.clock() if now is None else now
        if self.conn is None:
            out = []
            with self._lock:
                for aid, a in list(self._rows.items()):
                    if a.status in ("pending", "granted") and now >= a.expires_at:
                        self._rows[aid] = replace(a, status="expired")
                        out.append(self._rows[aid])
        else:
            with self.conn.cursor() as cur:
                cur.execute(
                    "UPDATE app.approvals SET status = 'expired' WHERE status IN ('pending', "
                    f"'granted') AND expires_at <= %s RETURNING {COLUMNS}",
                    (now,),
                )
                out = [_row(r) for r in cur.fetchall()]
            self.conn.commit()
        for a in out:
            self._emit("approval_expired", a)
        return out

    def get(self, approval_id: str) -> Approval | None:
        if self.conn is None:
            with self._lock:
                return self._rows.get(approval_id)
        with self.conn.cursor() as cur:
            cur.execute(
                f"SELECT {COLUMNS} FROM app.approvals WHERE approval_id = %s", (approval_id,)
            )
            r = cur.fetchone()
        self.conn.commit()
        return _row(r) if r else None


def as_dict(a: Approval) -> dict[str, Any]:
    return asdict(a)
