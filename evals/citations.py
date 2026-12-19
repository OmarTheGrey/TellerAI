"""The citation check (WP 4.6; contracts section 10 "Metrics", hallucination part two; C6.e).

`check_citations(transcript)` reads one stored conversation (`{"messages": [...]}`, as the runner
writes it) and returns a problem for:

- `unknown_document`: a reply cites a document that isn't in the knowledge base;
- `not_retrieved`: a reply cites a document no search returned in this conversation (search
  results in tool messages, or the benchmark host's own searches recorded on `raw_data`);
- `no_policy_found`: the searches before a reply all came back empty, yet the reply cites a
  document or answers without saying it doesn't know (`evals.unanswerable.classify`);
- `unsupported`: only when the judge's `supported` question is in use and a `judge` is passed; the
  judge isn't in use (results/judge/kappa.json), so by default this check doesn't run.

Every problem names the message it was found in.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from typing import Any

from pydantic import BaseModel

from evals.catalog import document_ids
from evals.metrics import _get, retrieved_documents
from evals.unanswerable import classify
from teller.core.citations import markers

Judge = Callable[[str, list[str]], bool]
SEARCHES = ("search_policy", "KB_search")


class CitationProblem(BaseModel):
    kind: str
    doc_id: str = ""
    message_index: int
    detail: str = ""


def known_documents() -> frozenset[str]:
    from teller.knowledge.corpus import added_documents

    return document_ids() | {d.id for d in added_documents()}


def _empty(content: str) -> bool:
    from teller.core.context import parse_search

    text = content.strip()
    try:
        if json.loads(text) == []:
            return True
    except json.JSONDecodeError:
        pass
    return not parse_search(text)


def _host_searches(m: Any) -> list[list[str]]:
    raw = _get(m, "raw_data") or {}
    found = raw.get("teller_search") if isinstance(raw, Mapping) else None
    return [list(s.get("doc_ids") or []) for s in found or []]


def check_citations(
    transcript: Mapping[str, Any], judge: Judge | None = None
) -> list[CitationProblem]:
    messages = list(transcript.get("messages") or [])
    docs = known_documents()
    got = retrieved_documents(messages)
    calls: dict[str, str] = {}
    problems: list[CitationProblem] = []
    # Searches since the last reply: None (no search), True (all empty), False (something found).
    empty: bool | None = None
    for i, m in enumerate(messages):
        role = _get(m, "role")
        for tc in _get(m, "tool_calls") or []:
            fn = _get(tc, "function") or {}
            calls[str(_get(tc, "id"))] = str(_get(tc, "name") or _get(fn, "name") or "")
        if role == "tool" and calls.get(str(_get(m, "id") or _get(m, "tool_call_id"))) in SEARCHES:
            now_empty = _empty(str(_get(m, "content") or ""))
            empty = now_empty if empty is None else (empty and now_empty)
        if role != "assistant":
            continue
        for ids in _host_searches(m):
            empty = (not ids) if empty is None else (empty and not ids)
        if not _get(m, "content"):
            continue
        text = str(_get(m, "content"))
        cited = markers(text)
        for d in cited:
            if d not in docs:
                problems.append(CitationProblem(kind="unknown_document", doc_id=d, message_index=i))
            elif d not in got:
                problems.append(CitationProblem(kind="not_retrieved", doc_id=d, message_index=i))
        if empty and (cited or not classify(text)["abstained"]):
            problems.append(CitationProblem(
                kind="no_policy_found", message_index=i,
                detail="the searches before this reply found nothing, but it didn't say it "
                       "doesn't know"))  # fmt: skip
        if judge is not None and cited and not judge(text, [d for d in cited if d in got]):
            problems.append(CitationProblem(kind="unsupported", message_index=i))
        empty = None
    return problems
