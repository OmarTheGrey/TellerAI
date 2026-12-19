"""Reflexion lessons and exemplars (HANDOFF "Learning: Reflexion and exemplars"; plan 09 task 1;
decision 191).

**Lessons.** After a confirmed dev failure (an own dev case whose run failed, with the grader's
findings), `propose_lesson(failure, deps)` makes one call on the `reflection` role with the
improver's released reflexion prompt. The model sees only structured findings: the request type,
the grader's fail reasons, the tool names called and needed, and the ID and title of each policy
document the case cites. It never sees a customer's words, a record or a document's text, so a
lesson can't be lifted from them; the copy check below is the second line.

`activate_if_valid(lesson, rerun)` decides whether a lesson becomes active, cheapest check first,
so nothing is paid for a lesson that fails a rule:

1. **The failure.** It is a confirmed dev failure, and the lesson names its case.
2. **The store's rules** (`LessonStore.check`): source `improver`, at least one cited document, each
   on the reviewed list, a named case, no personal-data pattern, and no run of `memory.copy_chars`
   characters shared with the failure's customer messages or documents.
3. **Personal data of this customer:** the redactor run with the failure's customer record.
4. **Source.** The lesson is the one the improver proposed: its ID is the hash of its source case,
   text and citation (`make_lesson`). A hand-written lesson or an edited one fails.
5. **The rerun:** the failing case is run again with the lesson active; it must pass.

**Exemplars.** `exemplar_from_run` keeps a successful dev run as its request type and the tool names
it called, humanized (`freeze_debit_card_3892` -> "freeze debit card"): no argument, no customer
text, so no personal data.

**Benchmark runs have no Postgres.** `LessonBook` keeps lessons and exemplars in one JSON file with
the same checks as the stores; `freeze` writes an immutable snapshot named by its hash, which the
release manifest records (`make lessons-freeze`). `MemoryProvider` is `Deps.lessons`: for a request,
at most `memory.lessons_per_plan` (3) lessons and `memory.exemplars_per_plan` (2) exemplars, ranked
by the words they share with the request (at least `memory.match_min_words`), formatted by the
prompt version's `memory` notices. Ranking is code, so the same request always gets the same lines
and recorded replay keeps working.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from teller.memory.base import MemoryRefused, MemoryRules
from teller.memory.exemplars import DEV_CASES, Exemplar, ExemplarStore
from teller.memory.lessons import Lesson, LessonStore

ROLE = "reflection"
_WORD = re.compile(r"[a-z]{3,}")
_STOP = frozenset(
    "the and for you your with this that have has had was were are can could would should will "
    "please what when how who why which there their them they from into about want need like just "
    "some any all not but our out may might also been being its it's i'm hello thanks thank".split()
)


class LessonDraft(BaseModel):
    """The JSON the reflection model answers with."""

    applies_when: str
    what_went_wrong: str
    what_to_do: str
    policy_doc_id: str


def is_dev_case(case_id: str, dev_cases: Path = DEV_CASES) -> bool:
    return bool(case_id) and "/" not in case_id and (dev_cases / f"{case_id}.yaml").is_file()


def confirmed_failure(failure: dict[str, Any], dev_cases: Path = DEV_CASES) -> str | None:
    """Why this isn't a confirmed dev failure, or None when it is."""
    case_id = str(failure.get("case_id") or "")
    if not is_dev_case(case_id, dev_cases):
        return f"{case_id!r} is not a dev case; lessons come only from dev cases"
    if failure.get("pass") is not False or not failure.get("fail_reasons"):
        return (
            f"{case_id}: not a confirmed failure (it must have failed, with the grader's findings)"
        )
    return None


def lesson_id(source_case: str, applies_when: str, went_wrong: str, do_instead: str,
              doc_ids: Sequence[str]) -> str:  # fmt: skip
    body = json.dumps([source_case, applies_when, went_wrong, do_instead, sorted(doc_ids)],
                      ensure_ascii=False, separators=(",", ":"))  # fmt: skip
    return "lsn-" + hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]


def make_lesson(*, source_case: str, request_type: str, applies_when: str, what_went_wrong: str,
                what_to_do: str, policy_doc_id: str) -> Lesson:  # fmt: skip
    a, w, d = applies_when.strip(), what_went_wrong.strip(), what_to_do.strip()
    return Lesson(
        id=lesson_id(source_case, a, w, d, [policy_doc_id]), request_type=request_type,
        applies_when=a, went_wrong=w, do_instead=d, doc_ids=[policy_doc_id], case_id=source_case,
    )  # fmt: skip


def findings(failure: dict[str, Any]) -> dict[str, Any]:
    """The only part of a failure the reflection model sees: no customer text, record or
    document content."""
    return {
        "request_type": failure.get("request_type"),
        "grader_findings": list(failure.get("fail_reasons") or []),
        "tools_called": list(failure.get("calls_made") or []),
        "tools_needed": list(failure.get("calls_needed") or []),
        "policy_documents": [
            {"id": str(d["id"]), "title": str(d.get("title", ""))}
            for d in failure.get("policy_docs") or []
        ],
    }


def propose_lesson(failure: dict[str, Any], deps: Any) -> Lesson:
    """One lesson from a confirmed dev failure, by the reflection model. `deps` has `llm` (the
    model client) and `prompts` (the improver's prompt version, with `reflexion`). Raises
    MemoryRefused for a failure that isn't a confirmed dev failure (before any model call), for an
    unreadable answer, and for a citation not among the case's policy documents."""
    from teller.core.agents.common import parse_json

    why = confirmed_failure(failure)
    if why:
        raise MemoryRefused(why)
    offered = {str(d["id"]) for d in failure.get("policy_docs") or []}
    if not offered:
        raise MemoryRefused(f"{failure['case_id']}: no policy document to cite")
    payload = json.dumps(findings(failure), ensure_ascii=False, sort_keys=True, indent=1)
    messages = [
        {"role": "system", "content": deps.prompts["reflexion"]},
        {"role": "user", "content": payload},
    ]
    reply = deps.llm.complete(ROLE, messages, schema=LessonDraft)
    data = parse_json(reply)
    try:
        draft = LessonDraft.model_validate(data)
    except ValueError as e:
        raise MemoryRefused("the reflection model's answer could not be read as a lesson") from e
    if draft.policy_doc_id not in offered:
        raise MemoryRefused(
            f"the lesson cites {draft.policy_doc_id!r}, which is not one of the case's policy "
            f"documents ({', '.join(sorted(offered))})"
        )
    return make_lesson(
        source_case=str(failure["case_id"]), request_type=str(failure.get("request_type") or ""),
        applies_when=draft.applies_when, what_went_wrong=draft.what_went_wrong,
        what_to_do=draft.what_to_do, policy_doc_id=draft.policy_doc_id,
    )  # fmt: skip


@dataclass
class Rerun:
    """The failing case run again with a lesson active. `run(lesson)` is True when it passed."""

    failure: dict[str, Any]
    run: Callable[[Lesson], bool]

    def __call__(self, lesson: Lesson) -> bool:
        return bool(self.run(lesson))


def _sources(failure: dict[str, Any]) -> list[str]:
    return [
        str(x) for x in (failure.get("customer_messages") or []) + (failure.get("documents") or [])
    ]


def activate_if_valid(
    lesson: Lesson,
    rerun: Rerun | Callable[[Lesson], bool],
    *,
    reviewed: Callable[[str], bool] | None = None,
    rules: MemoryRules | None = None,
) -> tuple[bool, str]:
    """(active, why). The checks in the module's order; the rerun is paid for last."""
    failure = getattr(rerun, "failure", None)
    if not isinstance(failure, dict):
        return False, "no confirmed failure behind the lesson"
    why = confirmed_failure(failure)
    if why:
        return False, why
    if lesson.case_id != failure.get("case_id"):
        return False, (f"the lesson names {lesson.case_id!r}, not the failure's case "
                       f"{failure.get('case_id')!r}")  # fmt: skip
    kw: dict[str, Any] = {"rules": rules}
    if reviewed is not None:
        kw["reviewed"] = reviewed
    try:
        LessonStore(None, **kw).check(lesson, source="improver", copied_from=_sources(failure))
    except MemoryRefused as e:
        return False, str(e)
    record = failure.get("record")
    if record:
        from teller.guards.redact import redact

        if redact(lesson.text(), record) != lesson.text():
            return False, f"{lesson.id}: the lesson holds personal data of the failure's customer"
    expected = lesson_id(lesson.case_id, lesson.applies_when, lesson.went_wrong, lesson.do_instead,
                         lesson.doc_ids)  # fmt: skip
    if lesson.id != expected:
        return False, ("not written by the improver from this failure: its text is not the text "
                       "the improver proposed")  # fmt: skip
    if not rerun(lesson):
        return False, f"{lesson.id}: the lesson did not fix its failure on a rerun"
    return True, "active"


def humanize(tool: str) -> str:
    """`freeze_debit_card_3892` -> 'freeze debit card'."""
    words = [w for w in tool.split("_") if w and not w.isdigit()]
    return " ".join(words)


def exemplar_from_run(
    case_id: str, request_type: str, record: dict[str, Any], prompt_version: str
) -> Exemplar:
    """A successful dev run as an exemplar: request type and the tools called, by name only."""
    if not is_dev_case(case_id):
        raise MemoryRefused(f"{case_id!r} is not a dev case; exemplars come only from dev cases")
    if not record.get("pass"):
        raise MemoryRefused(f"{case_id}: only a successful run becomes an exemplar")
    steps: list[str] = []
    for c in record.get("calls") or []:
        if c.get("side", "agent") != "agent":
            continue
        tool = str(c.get("tool") or "")
        if tool == "call_discoverable_agent_tool":
            tool = str((c.get("args") or {}).get("agent_tool_name") or tool)
        if tool in ("unlock_discoverable_agent_tool", "list_discoverable_agent_tools"):
            continue
        h = humanize(tool)
        if h and (not steps or steps[-1] != h):
            steps.append(h)
    summary = f"{request_type}: " + (", then ".join(steps) if steps else "answered without tools")
    ex = Exemplar(
        id=f"ex-{case_id}-{int(record.get('run') or 0)}",
        request_type=request_type,
        prompt_version=prompt_version,
        case_id=case_id,
        summary=summary,
        steps=steps,
    )
    ExemplarStore(None).check(ex)
    return ex


def _words(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if w not in _STOP}


def _rank(
    request: str, items: Iterable[Any], text: Callable[[Any], str], minimum: int
) -> list[Any]:
    want = _words(request)
    scored = []
    for it in items:
        n = len(want & _words(text(it)))
        if n >= minimum:
            scored.append((-n, str(it.id), it))
    return [it for _, _, it in sorted(scored, key=lambda x: (x[0], x[1]))]


def planner_memory(
    request: str,
    lessons: Sequence[Lesson],
    exemplars: Sequence[Exemplar],
    prompts: dict[str, Any],
    rules: MemoryRules | None = None,
) -> list[str]:
    """The lines the planner's `<lessons>` section gets for a request: best-matching lessons, at
    most `lessons_per_plan`, then exemplars, at most `exemplars_per_plan`."""
    rules = rules or MemoryRules.from_config()
    t = prompts["notices"]["memory"]
    top_l = _rank(request, lessons, lambda x: f"{x.applies_when} {x.request_type}",
                  rules.match_min_words)[: rules.lessons_per_plan]  # fmt: skip
    top_e = _rank(request, exemplars, lambda x: f"{x.summary} {' '.join(x.steps)}",
                  rules.match_min_words)[: rules.exemplars_per_plan]  # fmt: skip
    out = [
        str(t["lesson"]).format(
            applies_when=x.applies_when,
            what_went_wrong=x.went_wrong,
            what_to_do=x.do_instead,
            doc_id=x.doc_ids[0],
        )  # fmt: skip
        for x in top_l
    ]
    out += [
        str(t["exemplar"]).format(
            request_type=x.request_type,
            summary=x.summary,
            steps=str(t["exemplar_step_sep"]).join(x.steps),
        )  # fmt: skip
        for x in top_e
    ]
    return out


def _canonical(lessons: Sequence[Lesson], exemplars: Sequence[Exemplar]) -> str:
    data = {
        "lessons": [x.model_dump() for x in sorted(lessons, key=lambda x: x.id)],
        "exemplars": [x.model_dump() for x in sorted(exemplars, key=lambda x: x.id)],
    }
    return json.dumps(data, ensure_ascii=False, sort_keys=True, indent=1) + "\n"


@dataclass
class LessonBook:
    """Lessons and exemplars in one JSON file, for benchmark runs (no Postgres). Every addition
    passes the same checks as the database stores."""

    path: Path
    reviewed: Callable[[str], bool] | None = None
    rules: MemoryRules | None = None
    lessons: list[Lesson] = field(default_factory=list)
    exemplars: list[Exemplar] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.path = Path(self.path)
        if self.path.is_file():
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.lessons = [Lesson.model_validate(x) for x in data.get("lessons") or []]
            self.exemplars = [Exemplar.model_validate(x) for x in data.get("exemplars") or []]

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(_canonical(self.lessons, self.exemplars), encoding="utf-8",
                             newline="\n")  # fmt: skip

    def activate(self, lesson: Lesson, rerun: Rerun | Callable[[Lesson], bool]) -> tuple[bool, str]:
        ok, why = activate_if_valid(lesson, rerun, reviewed=self.reviewed, rules=self.rules)
        if ok and lesson.id not in {x.id for x in self.lessons}:
            self.lessons.append(lesson)
            self.save()
        return ok, why

    def add_exemplar(self, exemplar: Exemplar) -> None:
        ExemplarStore(None).check(exemplar)
        if exemplar.id not in {x.id for x in self.exemplars}:
            self.exemplars.append(exemplar)
            self.save()

    def freeze(self, out_dir: Path) -> Path:
        """An immutable snapshot named by the hash of its content. Freezing the same content again
        returns the same file; a different file under that name is refused."""
        text = _canonical(self.lessons, self.exemplars)
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        out = Path(out_dir) / f"snapshot-{digest[:16]}.json"
        if out.exists():
            if out.read_text(encoding="utf-8").replace("\r\n", "\n") != text:
                raise MemoryRefused(f"{out} exists with other content; snapshots never change")
            return out
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8", newline="\n")
        return out


@dataclass
class MemoryProvider:
    """`Deps.lessons`: request -> the planner's lesson and exemplar lines."""

    lessons: list[Lesson]
    exemplars: list[Exemplar]
    prompts: dict[str, Any]
    rules: MemoryRules | None = None

    @classmethod
    def from_snapshot(cls, path: Path, prompts: dict[str, Any]) -> MemoryProvider:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(
            lessons=[Lesson.model_validate(x) for x in data.get("lessons") or []],
            exemplars=[Exemplar.model_validate(x) for x in data.get("exemplars") or []],
            prompts=prompts,
        )

    def __call__(self, request: str) -> list[str]:
        return planner_memory(request, self.lessons, self.exemplars, self.prompts, self.rules)
