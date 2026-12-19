"""The hash-chained audit log (contracts section 7; HANDOFF "Approvals and audit").

Every decision is a row: sequence number, time, actor, event, rule, prompt version, trace ID,
thread, a redacted payload, the previous row's hash and its own hash. Each row's hash covers all
of its other fields, including the previous hash, so an edited row breaks its own hash and a removed
row breaks the next row's link. A row removed from the end leaves nothing to break, so every sink
also keeps a head (last sequence number and hash) apart from the rows: verification compares the
rows with the head and reports the first missing sequence number.

Sinks: `PostgresSink` (`ops/sql/061_audit.sql`: append only by trigger, head moved by trigger and
only forward), `FileSink` (benchmark runs, no Postgres: JSON lines plus a `.head` file), and
`MemorySink`. `make audit-verify` runs `python -m teller.gate.audit verify`.

What it can't do: someone who can rewrite the whole chain and the head together (a database
superuser with triggers off, or write access to both files) can forge a consistent log. Keeping a
copy of the head elsewhere (the trace backend, a CI artifact) is the remedy; noted in decision 166.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

GENESIS = "0" * 64
FIELDS = (
    "seq", "ts", "actor", "event", "rule_id", "prompt_version", "trace_id", "thread_id",
    "payload", "prev_hash",
)  # fmt: skip


def row_hash(row: dict[str, Any]) -> str:
    body = json.dumps(
        {k: row[k] for k in FIELDS}, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ChainReport:
    ok: bool
    first_bad_seq: int | None = None
    reason: str = ""
    rows: int = 0


class Sink(Protocol):
    def head(self) -> tuple[int, str]: ...

    def append(self, build: Callable[[int, str], dict[str, Any]]) -> dict[str, Any]: ...

    def rows(self) -> list[dict[str, Any]]: ...


class MemorySink:
    def __init__(self) -> None:
        self._rows: list[dict[str, Any]] = []
        self._head = (0, GENESIS)
        self._lock = threading.Lock()

    def head(self) -> tuple[int, str]:
        return self._head

    def append(self, build: Callable[[int, str], dict[str, Any]]) -> dict[str, Any]:
        with self._lock:
            seq, prev = self._head
            row = build(seq + 1, prev)
            self._rows.append(row)
            self._head = (row["seq"], row["hash"])
            return row

    def rows(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self._rows]


class FileSink:
    """JSON lines, one row each, plus `<path>.head` holding the last sequence number and hash."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.head_path = self.path.with_name(self.path.name + ".head")
        self._lock = threading.Lock()

    def head(self) -> tuple[int, str]:
        if not self.head_path.is_file():
            return 0, GENESIS
        data = json.loads(self.head_path.read_text(encoding="utf-8"))
        return int(data["seq"]), str(data["hash"])

    def append(self, build: Callable[[int, str], dict[str, Any]]) -> dict[str, Any]:
        with self._lock:
            seq, prev = self.head()
            row = build(seq + 1, prev)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
            tmp = self.head_path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"seq": row["seq"], "hash": row["hash"]}), encoding="utf-8")
            os.replace(tmp, self.head_path)
            return row

    def rows(self) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        lines = self.path.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines if line.strip()]


COLUMNS = (
    "seq, ts, actor, event, rule_id, prompt_version, trace_id, thread_id, payload, prev_hash, hash"
)


class PostgresSink:
    """`app.audit_log` and `app.audit_head` (061_audit.sql). One transaction per row; the head row
    is locked while the next sequence number is chosen, so concurrent writers stay in order."""

    def __init__(self, conn: Any) -> None:
        self.conn = conn

    def head(self) -> tuple[int, str]:
        with self.conn.cursor() as cur:
            cur.execute("SELECT seq, hash FROM app.audit_head WHERE id")
            got = cur.fetchone()
        self.conn.commit()
        return (int(got[0]), str(got[1])) if got else (0, GENESIS)

    def append(self, build: Callable[[int, str], dict[str, Any]]) -> dict[str, Any]:
        with self.conn.cursor() as cur:
            cur.execute("SELECT seq, hash FROM app.audit_head WHERE id FOR UPDATE")
            seq, prev = cur.fetchone()
            row = build(int(seq) + 1, str(prev))
            cur.execute(
                f"INSERT INTO app.audit_log ({COLUMNS}) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (row["seq"], row["ts"], row["actor"], row["event"], row["rule_id"],
                 row["prompt_version"], row["trace_id"], row["thread_id"],
                 json.dumps(row["payload"], ensure_ascii=False), row["prev_hash"], row["hash"]),
            )  # fmt: skip
        self.conn.commit()
        return row

    def rows(self) -> list[dict[str, Any]]:
        with self.conn.cursor() as cur:
            cur.execute(f"SELECT {COLUMNS} FROM app.audit_log ORDER BY seq")
            got = cur.fetchall()
        self.conn.commit()
        keys = [c.strip() for c in COLUMNS.split(",")]
        out = []
        for r in got:
            row = dict(zip(keys, r, strict=True))
            if isinstance(row["payload"], str):
                row["payload"] = json.loads(row["payload"])
            row["seq"], row["ts"] = int(row["seq"]), float(row["ts"])
            out.append(row)
        return out


def _redact(payload: Any) -> Any:
    from teller.guards.redact import redact_obj

    return json.loads(json.dumps(redact_obj(payload), ensure_ascii=False, default=str))


class AuditLog:
    def __init__(
        self,
        sink: Sink,
        *,
        clock: Callable[[], float] = time.time,
        redact: Callable[[Any], Any] = _redact,
    ) -> None:
        self.sink = sink
        self.clock = clock
        self.redact = redact

    def append(
        self,
        actor: str,
        event: str,
        rule_id: str,
        prompt_version: str,
        trace_id: str,
        thread_id: str,
        payload: Any,
    ) -> int:
        clean = self.redact(payload)
        ts = float(self.clock())

        def build(seq: int, prev: str) -> dict[str, Any]:
            row = {
                "seq": seq, "ts": ts, "actor": actor, "event": event, "rule_id": rule_id or "",
                "prompt_version": prompt_version or "", "trace_id": trace_id or "",
                "thread_id": thread_id or "", "payload": clean, "prev_hash": prev,
            }  # fmt: skip
            row["hash"] = row_hash(row)
            return row

        return int(self.sink.append(build)["seq"])

    def verify_chain(self) -> ChainReport:
        rows = sorted(self.sink.rows(), key=lambda r: int(r["seq"]))
        prev, want = GENESIS, 1
        for row in rows:
            seq = int(row["seq"])
            if seq != want:
                return ChainReport(False, want, f"missing sequence number {want}", len(rows))
            if row.get("prev_hash") != prev:
                return ChainReport(
                    False, seq, f"row {seq} doesn't link to row {seq - 1}", len(rows)
                )
            if row_hash(row) != row.get("hash"):
                return ChainReport(False, seq, f"row {seq} was edited", len(rows))
            prev, want = str(row["hash"]), want + 1
        head_seq, head_hash = self.sink.head()
        last = want - 1
        if head_seq > last:
            return ChainReport(False, last + 1, f"missing sequence number {last + 1}", len(rows))
        if head_seq < last or (last and head_hash != prev):
            return ChainReport(
                False, last, f"row {last} doesn't match the recorded head", len(rows)
            )
        return ChainReport(True, None, "chain verified", len(rows))


# ---------------------------------------------------------------------------------------------
# Hooks: gate decisions and approval events become rows
# ---------------------------------------------------------------------------------------------


def gate_hook(audit: AuditLog) -> Callable[[Any, Any, Any], None]:
    """For `RecordingGate(on_verdict=...)`: one row per gate decision, with rule and trace."""

    def on_verdict(call: Any, ctx: Any, verdict: Any) -> None:
        tool = call.inner.tool if getattr(call, "inner", None) is not None else call.tool
        audit.append(
            actor="gate",
            event=f"gate_{verdict.verdict}",
            rule_id=verdict.rule_id,
            prompt_version=getattr(ctx, "prompt_version", ""),
            trace_id=getattr(ctx, "thread_id", ""),
            thread_id=getattr(ctx, "thread_id", ""),
            payload={"tool": tool, "call_hash": call.call_hash, "reason": verdict.reason},
        )

    return on_verdict


def approval_hook(audit: AuditLog, prompt_version: str = "") -> Callable[[str, Any], None]:
    """For `ApprovalStore(on_event=...)`: requests, decisions, consumption and expiry."""

    def on_event(event: str, a: Any) -> None:
        actor = a.decided_by if event in ("approval_granted", "approval_declined") else "system"
        audit.append(
            actor=actor or "system",
            event=event,
            rule_id=a.rule_id,
            prompt_version=prompt_version,
            trace_id=a.thread_id,
            thread_id=a.thread_id,
            payload={"approval_id": a.approval_id, "call_hash": a.call_hash, "status": a.status},
        )

    return on_event


# ---------------------------------------------------------------------------------------------
# make audit-verify
# ---------------------------------------------------------------------------------------------

DEFAULT_FILE = Path("results") / "audit" / "audit.jsonl"


def main(argv: list[str]) -> int:
    import argparse

    p = argparse.ArgumentParser(prog="python -m teller.gate.audit")
    p.add_argument("command", choices=["verify"])
    p.add_argument("--file", help="a file chain (benchmark runs)")
    p.add_argument("--dsn", default=os.environ.get("TELLER_AUDIT_DSN"), help="Postgres")
    a = p.parse_args(argv)
    if a.dsn and not a.file:
        import psycopg

        with psycopg.connect(a.dsn) as conn:
            report = AuditLog(PostgresSink(conn)).verify_chain()
        where = "app.audit_log"
    else:
        path = Path(a.file) if a.file else DEFAULT_FILE
        if not path.is_file():
            print(f"audit-verify: no audit log at {path}")
            return 2
        report = AuditLog(FileSink(path)).verify_chain()
        where = str(path)
    if report.ok:
        print(f"audit-verify: {where}: {report.rows} rows, chain verified")
        return 0
    print(f"audit-verify: {where}: FAILED at sequence {report.first_bad_seq}: {report.reason}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
