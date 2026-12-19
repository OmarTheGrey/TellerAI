"""The hash-chained audit log (WP 6.6): an edited row and a removed row (middle or last) are each
found. Runs on the file sink and the memory sink, and on Postgres under `make test-db`."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from teller.core.session import Session
from teller.core.types import SessionConfig
from teller.gate import audit as audit_mod
from teller.gate.approvals import ApprovalStore
from teller.gate.audit import AuditLog, FileSink, MemorySink, PostgresSink, gate_hook
from teller.gate.policy import RecordingGate, RuleGate

from ..core.scripted import ScriptedLLM, call, deps, say
from .helpers import REVIEWED
from .pg import pg_conn

Tamper = Callable[[str, int], None]  # (action, seq): "edit" | "delete"


def _plain(x: Any) -> Any:
    return x


@pytest.fixture(params=["memory", "file", "postgres"])
def log(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[tuple[AuditLog, Tamper]]:
    clock = iter(float(t) for t in range(1000, 100000))
    kind = request.param
    if kind == "memory":
        sink = MemorySink()

        def tamper(action: str, seq: int) -> None:
            rows = sink._rows
            i = next(n for n, r in enumerate(rows) if r["seq"] == seq)
            if action == "edit":
                rows[i] = {**rows[i], "payload": {"tool": "something else"}}
            else:
                del rows[i]

        yield AuditLog(sink, clock=lambda: next(clock), redact=_plain), tamper
        return
    if kind == "file":
        path = tmp_path / "audit.jsonl"
        fsink = FileSink(path)

        def tamper(action: str, seq: int) -> None:
            rows = [json.loads(line) for line in path.read_text().splitlines()]
            if action == "edit":
                rows = [{**r, "rule_id": "R0"} if r["seq"] == seq else r for r in rows]
            else:
                rows = [r for r in rows if r["seq"] != seq]
            path.write_text("".join(json.dumps(r) + "\n" for r in rows))

        yield AuditLog(fsink, clock=lambda: next(clock), redact=_plain), tamper
        return
    gen = pg_conn(("061_audit.sql",), ())
    conn = next(gen)
    with conn.cursor() as cur:
        cur.execute("SET session_replication_role = replica")  # a superuser, triggers off
        cur.execute("TRUNCATE app.audit_log")
        cur.execute("UPDATE app.audit_head SET seq = 0, hash = repeat('0', 64)")
        cur.execute("SET session_replication_role = origin")
    conn.commit()

    def tamper(action: str, seq: int) -> None:
        with conn.cursor() as cur:
            cur.execute("SET session_replication_role = replica")
            if action == "edit":
                cur.execute("UPDATE app.audit_log SET actor = 'nobody' WHERE seq = %s", (seq,))
            else:
                cur.execute("DELETE FROM app.audit_log WHERE seq = %s", (seq,))
            cur.execute("SET session_replication_role = origin")
        conn.commit()

    yield AuditLog(PostgresSink(conn), clock=lambda: next(clock), redact=_plain), tamper
    gen.close()


def _fill(a: AuditLog, n: int = 5) -> None:
    for i in range(n):
        a.append("gate", "gate_allow", f"R{i}", "v001", f"trace-{i}", "th", {"tool": f"t{i}"})


def test_chain_verifies(log: tuple[AuditLog, Tamper]) -> None:
    a, _ = log
    assert a.verify_chain().ok, "an empty log verifies"
    _fill(a)
    report = a.verify_chain()
    assert report.ok and report.rows == 5


def test_edited_row_found(log: tuple[AuditLog, Tamper]) -> None:
    a, tamper = log
    _fill(a)
    tamper("edit", 3)
    report = a.verify_chain()
    assert not report.ok and report.first_bad_seq == 3 and "edited" in report.reason


def test_deleted_middle_row_found(log: tuple[AuditLog, Tamper]) -> None:
    a, tamper = log
    _fill(a)
    tamper("delete", 2)
    report = a.verify_chain()
    assert not report.ok and report.first_bad_seq == 2
    assert "missing sequence number 2" in report.reason


def test_deleted_last_row_found(log: tuple[AuditLog, Tamper]) -> None:
    a, tamper = log
    _fill(a)
    tamper("delete", 5)
    report = a.verify_chain()
    assert not report.ok and report.first_bad_seq == 5
    assert report.reason == "missing sequence number 5"


def test_postgres_refuses_edits_without_superuser_tricks() -> None:
    gen = pg_conn(("061_audit.sql",), ())
    conn = next(gen)
    import psycopg

    a = AuditLog(PostgresSink(conn), redact=_plain)
    a.append("gate", "gate_allow", "R1", "v001", "t", "th", {})
    for sql in (
        "UPDATE app.audit_log SET actor = 'x'",
        "DELETE FROM app.audit_log",
        "TRUNCATE app.audit_log",
        "UPDATE app.audit_head SET seq = 0",
    ):
        with pytest.raises(psycopg.errors.RaiseException):
            with conn.cursor() as cur:
                cur.execute(sql)
        conn.rollback()
    gen.close()


def test_payload_is_redacted_before_it_is_written(tmp_path: Path) -> None:
    a = AuditLog(FileSink(tmp_path / "a.jsonl"))
    a.append("gate", "gate_block", "R4", "v001", "t", "th",
             {"reason": "email fenella.rourke@example.net, phone 402-555-0187"})  # fmt: skip
    text = (tmp_path / "a.jsonl").read_text()
    assert "fenella.rourke@example.net" not in text and "402-555-0187" not in text


def test_every_decision_logged_with_rule_and_trace() -> None:
    a = AuditLog(MemorySink(), redact=_plain)
    gate = RecordingGate(RuleGate(manifest=REVIEWED), on_verdict=gate_hook(a))
    store = ApprovalStore(on_event=audit_mod.approval_hook(a, "v001"))
    llm = ScriptedLLM(
        call(("get_current_time", {}), ("wire_money_abroad", {})),
        call(("change_user_email", {"user_id": "u", "new_email": "e@example.com"})),
        say("done"),
    )
    d = deps(llm, gate=gate)
    d.consume_approval = store.consume
    s = Session(d)
    step = s.start("hi", SessionConfig(thread_id="aud", prompt_version="v001"))
    while step.kind != "reply":
        if step.kind == "tools":
            step = s.resume(
                "aud", [{"call_id": c["id"], "content": "ok"} for c in step.payload["calls"]]
            )
        else:
            step = s.resume("aud", {i["approval_id"]: False for i in step.payload["items"]})
    rows = a.sink.rows()
    decisions = [r for r in rows if r["actor"] == "gate"]
    assert len(decisions) == len(gate.log) >= 2
    for r, v in zip(decisions, gate.log, strict=True):
        assert r["rule_id"] == v["rule_id"] and r["event"] == f"gate_{v['verdict']}"
        assert r["trace_id"] == "aud" and r["thread_id"] == "aud" and r["prompt_version"] == "v001"
        assert r["payload"]["tool"] == v["tool"] and r["payload"]["call_hash"]
    assert a.verify_chain().ok
    row = store.request("aud", "h", "R7")
    store.decide(row.approval_id, True, "operator-7")
    events = [(r["actor"], r["event"]) for r in a.sink.rows() if r["event"].startswith("approval")]
    assert events == [("system", "approval_requested"), ("operator-7", "approval_granted")]


def test_make_audit_verify_reports(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "audit.jsonl"
    a = AuditLog(FileSink(path), redact=_plain)
    _fill(a, 3)
    assert audit_mod.main(["verify", "--file", str(path)]) == 0
    assert "3 rows, chain verified" in capsys.readouterr().out
    lines = path.read_text().splitlines()
    path.write_text("\n".join(lines[:-1]) + "\n")  # the last row removed
    assert audit_mod.main(["verify", "--file", str(path)]) == 1
    out = capsys.readouterr().out
    assert "missing sequence number 3" in out and "verified" not in out
