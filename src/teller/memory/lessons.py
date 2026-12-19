"""Lessons (HANDOFF "Memory and retrieval", "Learning: Reflexion and exemplars"; WP 4.5).

General advice from a confirmed dev failure, written by the improver and nothing else (its own
database role, and `source` must be `improver`). A lesson must cite at least one reviewed policy
document, must hold no personal data, and must not copy text from the customer or from a document:
a poisoned lesson is an injection that persists. The caller passes the failing run's customer
messages and documents as `copied_from`; a lesson sharing `memory.copy_chars` characters in a row
with any of them is refused. A lesson expires 60 days after it was last used (`touch`). The fix-
on-rerun check before a lesson becomes active belongs to the improver (plan 09).
"""

from __future__ import annotations

import difflib
import re
from collections.abc import Callable, Sequence
from typing import Any, Literal

from pydantic import BaseModel, Field

from teller.memory.base import Clock, MemoryRefused, MemoryRules, personal_data, utcnow

_SPACE = re.compile(r"\s+")


class Lesson(BaseModel):
    id: str
    request_type: str
    applies_when: str
    went_wrong: str
    do_instead: str
    doc_ids: list[str] = Field(default_factory=list)
    case_id: str = ""

    def text(self) -> str:
        return f"{self.applies_when}\n{self.went_wrong}\n{self.do_instead}"

    # The names plan 09 gives these fields (decision 191); read-only views of the stored ones.
    @property
    def what_went_wrong(self) -> str:
        return self.went_wrong

    @property
    def what_to_do(self) -> str:
        return self.do_instead

    @property
    def policy_doc_id(self) -> str:
        return self.doc_ids[0] if self.doc_ids else ""

    @property
    def source_case(self) -> str:
        return self.case_id


def _norm(text: str) -> str:
    return _SPACE.sub(" ", text.lower()).strip()


def longest_shared(a: str, b: str) -> int:
    a, b = _norm(a), _norm(b)
    m = difflib.SequenceMatcher(None, a, b, autojunk=False).find_longest_match(0, len(a), 0, len(b))
    return int(m.size)


def _default_reviewed(doc_id: str) -> bool:
    from teller.knowledge.manifest import Manifest

    return Manifest.load().is_reviewed(doc_id)


class LessonStore:
    def __init__(
        self,
        conn: Any,
        *,
        clock: Clock = utcnow,
        rules: MemoryRules | None = None,
        reviewed: Callable[[str], bool] = _default_reviewed,
    ) -> None:
        self.conn = conn
        self.clock = clock
        self.rules = rules or MemoryRules.from_config()
        self.reviewed = reviewed

    def check(self, lesson: Lesson, *, source: str, copied_from: Sequence[str] = ()) -> None:
        """Every rule a lesson must pass before it is stored. Raises MemoryRefused."""
        if source != "improver":
            raise MemoryRefused(f"lessons are written by the improver only, not {source!r}")
        if not lesson.doc_ids:
            raise MemoryRefused(f"{lesson.id}: a lesson must cite a policy document")
        unreviewed = [d for d in lesson.doc_ids if not self.reviewed(d)]
        if unreviewed:
            raise MemoryRefused(f"{lesson.id}: cites documents not on the reviewed list: "
                                f"{', '.join(unreviewed)}")  # fmt: skip
        if not lesson.case_id:
            raise MemoryRefused(f"{lesson.id}: a lesson names the dev case it came from")
        if personal_data(lesson.text()):
            raise MemoryRefused(f"{lesson.id}: the lesson holds personal data")
        for src in copied_from:
            if longest_shared(lesson.text(), src) >= self.rules.copy_chars:
                raise MemoryRefused(
                    f"{lesson.id}: the lesson copies text from the customer or a document; "
                    "lessons are written in the improver's own words"
                )

    def add(
        self, lesson: Lesson, *, source: Literal["improver"], copied_from: Sequence[str] = ()
    ) -> None:
        self.check(lesson, source=source, copied_from=copied_from)
        now = self.clock()
        with self.conn.transaction(), self.conn.cursor() as cur:
            cur.execute(
                "INSERT INTO app.lessons (id, request_type, applies_when, went_wrong, do_instead,"
                " doc_ids, source, case_id, created_at, last_used_at)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (lesson.id, lesson.request_type, lesson.applies_when, lesson.went_wrong,
                 lesson.do_instead, list(lesson.doc_ids), source, lesson.case_id, now, now),
            )  # fmt: skip

    def active(self, request_type: str, limit: int = 3) -> list[Lesson]:
        """Lessons for this request type used within the idle limit, most recently used first."""
        limit = min(limit, self.rules.lessons_per_plan)
        with self.conn.transaction(), self.conn.cursor() as cur:
            cur.execute(  # the later of the store's and the database's clock, as for memory
                "SELECT id, request_type, applies_when, went_wrong, do_instead, doc_ids, case_id"
                " FROM app.lessons WHERE request_type = %s"
                " AND last_used_at > greatest(%s, now()) - make_interval(days => %s)"
                " ORDER BY last_used_at DESC, id LIMIT %s",
                (request_type, self.clock(), self.rules.lesson_idle_days, limit),
            )
            rows = cur.fetchall()
        return [
            Lesson(id=r[0], request_type=r[1], applies_when=r[2], went_wrong=r[3],
                   do_instead=r[4], doc_ids=list(r[5]), case_id=r[6])
            for r in rows
        ]  # fmt: skip

    def touch(self, lesson_id: str) -> None:
        """The lesson was used: its 60 days start again."""
        with self.conn.transaction(), self.conn.cursor() as cur:
            cur.execute(
                "UPDATE app.lessons SET last_used_at = %s WHERE id = %s", (self.clock(), lesson_id)
            )
