"""Worlds: one copy of the bank's database each (contracts section 6).

A world is a tau2 banking `Environment` built from the benchmark's own toolkits, so every tool
behaves exactly as in the benchmark. Its state is the database dump plus the in-memory tool state
the benchmark keeps (unlocked agent tools, tools given to the customer, the read-log allowlist).

After every state-changing call the state is written to the backend in one transaction with the
call's idempotency record, so a restarted server loses nothing and a retried write returns the
first result instead of running again. `demo` is the long-lived world behind the web chat.
"""

from __future__ import annotations

import copy
import hashlib
import json
import threading
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Protocol

DEMO = "demo"


class WorldNotFound(KeyError):
    pass


class IdempotencyConflict(ValueError):
    """The same key was used for a different call."""


@dataclass(frozen=True)
class Exec:
    """What one tool call returned: the benchmark's text, its error flag, and whether this is a
    replay of an earlier call with the same idempotency key."""

    text: str
    error: bool
    replayed: bool = False


class Backend(Protocol):
    def load(self, world_id: str) -> dict[str, Any] | None: ...

    def save(
        self, world_id: str, state: dict[str, Any], idem: tuple[str, dict[str, Any]] | None
    ) -> None: ...

    def get_idem(self, world_id: str, key: str) -> dict[str, Any] | None: ...


class MemoryBackend:
    """Keeps serialized copies, so a reload goes through the same JSON round trip as Postgres."""

    def __init__(self) -> None:
        self.worlds: dict[str, str] = {}
        self.idem: dict[tuple[str, str], str] = {}

    def load(self, world_id: str) -> dict[str, Any] | None:
        raw = self.worlds.get(world_id)
        return None if raw is None else dict(json.loads(raw))

    def save(
        self, world_id: str, state: dict[str, Any], idem: tuple[str, dict[str, Any]] | None
    ) -> None:
        self.worlds[world_id] = json.dumps(state, sort_keys=True)
        if idem is not None:
            self.idem[(world_id, idem[0])] = json.dumps(idem[1], sort_keys=True)

    def get_idem(self, world_id: str, key: str) -> dict[str, Any] | None:
        raw = self.idem.get((world_id, key))
        return None if raw is None else dict(json.loads(raw))


class PostgresBackend:
    """Worlds and idempotency records in Postgres (001_bank.sql); one transaction per save."""

    def __init__(self, dsn: str, schema_sql: str | None = None) -> None:
        import psycopg

        self._psycopg = psycopg
        self.dsn = dsn
        if schema_sql:
            with psycopg.connect(dsn, autocommit=True) as conn:
                conn.execute(schema_sql)

    def load(self, world_id: str) -> dict[str, Any] | None:
        with self._psycopg.connect(self.dsn) as conn:
            row = conn.execute(
                "SELECT state FROM bank_world WHERE world_id = %s", (world_id,)
            ).fetchone()
        return None if row is None else dict(json.loads(row[0]))

    def save(
        self, world_id: str, state: dict[str, Any], idem: tuple[str, dict[str, Any]] | None
    ) -> None:
        with self._psycopg.connect(self.dsn) as conn, conn.transaction():
            conn.execute(
                "INSERT INTO bank_world (world_id, state) VALUES (%s, %s) "
                "ON CONFLICT (world_id) DO UPDATE SET state = EXCLUDED.state, updated_at = now()",
                (world_id, json.dumps(state, sort_keys=True)),
            )
            if idem is not None:
                conn.execute(
                    "INSERT INTO bank_idempotency (world_id, key, record) VALUES (%s, %s, %s)",
                    (world_id, idem[0], json.dumps(idem[1], sort_keys=True)),
                )

    def get_idem(self, world_id: str, key: str) -> dict[str, Any] | None:
        with self._psycopg.connect(self.dsn) as conn:
            row = conn.execute(
                "SELECT record FROM bank_idempotency WHERE world_id = %s AND key = %s",
                (world_id, key),
            ).fetchone()
        return None if row is None else dict(json.loads(row[0]))


@lru_cache(maxsize=1)
def _base_dump() -> str:
    from tau2.domains.banking_knowledge.environment import get_db

    return json.dumps(get_db().model_dump())


def _call_fingerprint(tool: str, args: dict[str, Any], requestor: str) -> str:
    raw = json.dumps({"tool": tool, "args": args, "by": requestor}, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class World:
    """One live environment and the lock that serializes calls into it."""

    def __init__(self, state: dict[str, Any]) -> None:
        from tau2.domains.banking_knowledge.data_model import TransactionalDB
        from tau2.domains.banking_knowledge.tools import KnowledgeTools, KnowledgeUserTools
        from tau2.environment.environment import Environment

        db = TransactionalDB.model_validate(state["db"])
        tools = KnowledgeTools(db)
        tools._agent_discoverable_tools_state = copy.deepcopy(state.get("agent_unlocked", {}))
        tools._user_discoverable_tools_state = copy.deepcopy(state.get("user_given", {}))
        tools.set_read_log_allowlist(set(state.get("read_log_allowlist", [])))
        self.env = Environment(
            domain_name="banking_knowledge",
            policy="",
            tools=tools,
            user_tools=KnowledgeUserTools(db),
        )
        self.lock = threading.Lock()

    def state(self) -> dict[str, Any]:
        tools: Any = self.env.tools
        return {
            "db": tools.db.model_dump(),
            "agent_unlocked": copy.deepcopy(tools.get_agent_discoverable_tools_state()),
            "user_given": copy.deepcopy(tools.get_user_discoverable_tools_state()),
            "read_log_allowlist": sorted(tools._read_log_allowlist),
        }

    def mutates(self, tool: str, requestor: str) -> bool:
        kit: Any = self.env.user_tools if requestor == "user" else self.env.tools
        return bool(kit.has_tool(tool) and kit.tool_mutates_state(tool))

    def hash(self) -> str:
        return str(self.env.get_db_hash())


class WorldStore:
    """Create, read, hash, dump and call into worlds, persisted through a backend."""

    def __init__(self, backend: Backend | None = None) -> None:
        self.backend: Backend = backend if backend is not None else MemoryBackend()
        self._live: dict[str, World] = {}
        self._guard = threading.Lock()

    def create(
        self,
        world_id: str,
        seed: dict[str, Any] | None = None,
        *,
        read_log_allowlist: list[str] | None = None,
    ) -> str:
        """A fresh world from the bank's base data, with `seed` merged in the way a benchmark task's
        `initialization_data.agent_data` is.
        Replaces any world with the same ID. Returns its hash."""
        from tau2.domains.banking_knowledge.data_model import TransactionalDB
        from tau2.utils.pydantic_utils import update_pydantic_model_with_dict

        db = TransactionalDB.model_validate(json.loads(_base_dump()))
        if seed:
            db = update_pydantic_model_with_dict(db, seed)
        state = {
            "db": db.model_dump(),
            "agent_unlocked": {},
            "user_given": {},
            "read_log_allowlist": sorted(read_log_allowlist or []),
        }
        world = World(state)
        with self._guard:
            self.backend.save(world_id, world.state(), None)
            self._live[world_id] = world
        return world.hash()

    def get(self, world_id: str) -> World:
        with self._guard:
            if world_id in self._live:
                return self._live[world_id]
            state = self.backend.load(world_id)
            if state is None:
                raise WorldNotFound(world_id)
            world = World(state)
            self._live[world_id] = world
            return world

    def forget(self, world_id: str) -> None:
        """Drop the cached copy, so the next get reloads from the backend (a restart, in tests)."""
        with self._guard:
            self._live.pop(world_id, None)

    def hash(self, world_id: str) -> str:
        return self.get(world_id).hash()

    def dump(self, world_id: str) -> dict[str, Any]:
        return dict(self.get(world_id).state()["db"])

    def execute(
        self,
        world_id: str,
        tool: str,
        args: dict[str, Any],
        *,
        requestor: str = "assistant",
        idempotency_key: str | None = None,
    ) -> Exec:
        """Run one call exactly as the benchmark would. With a key seen before, return the first
        result without running it again."""
        from tau2.data_model.message import ToolCall as TauToolCall

        world = self.get(world_id)
        fingerprint = _call_fingerprint(tool, args, requestor)
        with world.lock:
            if idempotency_key:
                earlier = self.backend.get_idem(world_id, idempotency_key)
                if earlier is not None:
                    if earlier.get("fingerprint") != fingerprint:
                        raise IdempotencyConflict(idempotency_key)
                    return Exec(text=earlier["text"], error=bool(earlier["error"]), replayed=True)
            msg = world.env.get_response(
                TauToolCall(id="bank", name=tool, arguments=args, requestor=requestor)
            )
            out = Exec(text=str(msg.content), error=bool(msg.error))
            if world.mutates(tool, requestor) or idempotency_key:
                idem = None
                if idempotency_key:
                    record = {"fingerprint": fingerprint, "text": out.text, "error": out.error}
                    idem = (idempotency_key, record)
                try:
                    self.backend.save(world_id, world.state(), idem)
                except Exception:
                    # Nothing was stored: drop the changed copy so memory matches the backend.
                    self.forget(world_id)
                    raise
            return out
