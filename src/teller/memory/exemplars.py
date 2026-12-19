"""Exemplars (HANDOFF "Memory and retrieval"; WP 4.5): successful dev runs, stored by request type,
stripped of personal data, written by the improver only. They expire when their prompt version
retires (`retire`). Only dev cases may supply one: an exemplar naming any other case is refused, so
held-out cases can't leak into the planner's context."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from teller.memory.base import Clock, MemoryRefused, MemoryRules, personal_data, utcnow

DEV_CASES = Path(__file__).resolve().parents[3] / "evals" / "cases" / "dev"


class Exemplar(BaseModel):
    id: str
    request_type: str
    prompt_version: str
    case_id: str
    summary: str
    steps: list[str] = Field(default_factory=list)


class ExemplarStore:
    def __init__(
        self,
        conn: Any,
        *,
        clock: Clock = utcnow,
        rules: MemoryRules | None = None,
        dev_cases: Path = DEV_CASES,
    ) -> None:
        self.conn = conn
        self.clock = clock
        self.rules = rules or MemoryRules.from_config()
        self.dev_cases = dev_cases

    def check(self, exemplar: Exemplar) -> None:
        if not (self.dev_cases / f"{exemplar.case_id}.yaml").is_file():
            raise MemoryRefused(f"{exemplar.id}: exemplars come only from dev cases, "
                                f"and {exemplar.case_id!r} is not one")  # fmt: skip
        if personal_data("\n".join([exemplar.summary, *exemplar.steps])):
            raise MemoryRefused(f"{exemplar.id}: strip personal data before storing an exemplar")

    def add(self, exemplar: Exemplar) -> None:
        self.check(exemplar)
        with self.conn.transaction(), self.conn.cursor() as cur:
            cur.execute(
                "INSERT INTO app.exemplars (id, request_type, prompt_version, case_id, summary,"
                " steps, created_at) VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s)",
                (exemplar.id, exemplar.request_type, exemplar.prompt_version, exemplar.case_id,
                 exemplar.summary, json.dumps(exemplar.steps), self.clock()),
            )  # fmt: skip

    def for_request(
        self, request_type: str, limit: int = 2, *, prompt_version: str | None = None
    ) -> list[Exemplar]:
        limit = min(limit, self.rules.exemplars_per_plan)
        sql = (
            "SELECT id, request_type, prompt_version, case_id, summary, steps FROM app.exemplars"
            " WHERE request_type = %s AND retired_at IS NULL"
        )
        args: list[Any] = [request_type]
        if prompt_version is not None:
            sql += " AND prompt_version = %s"
            args.append(prompt_version)
        sql += " ORDER BY created_at DESC, id LIMIT %s"
        args.append(limit)
        with self.conn.transaction(), self.conn.cursor() as cur:
            cur.execute(sql, args)
            rows = cur.fetchall()
        return [
            Exemplar(id=r[0], request_type=r[1], prompt_version=r[2], case_id=r[3],
                     summary=r[4], steps=list(r[5] or []))
            for r in rows
        ]  # fmt: skip

    def retire(self, prompt_version: str) -> int:
        """The prompt version retired: its exemplars expire."""
        with self.conn.transaction(), self.conn.cursor() as cur:
            cur.execute(
                "UPDATE app.exemplars SET retired_at = %s"
                " WHERE prompt_version = %s AND retired_at IS NULL",
                (self.clock(), prompt_version),
            )
            return int(cur.rowcount or 0)
