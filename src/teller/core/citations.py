"""Citations in replies, as markers and as data (contracts section 9; WP 4.6).

A reply cites a policy document with a `[doc:<id>]` marker after the claim. `reply_citations`
turns each marker into a `Citation`: the document ID, the claim (the sentence the marker ends), and
the span of the passage in that document that best matches the claim, `"<start>:<end>"` in its
content, so the web app opens the exact passage. A marker is only data-backed when the document was
retrieved by a search earlier in this conversation; any other marker is returned as a problem
(`unknown` when no search returned it). The reply text is never edited: a bad citation stays
visible to the checks (`evals/citations.py`) instead of being hidden.

Pure code: no model, no network, no benchmark import.
"""

from __future__ import annotations

import json
import re
from typing import Any

from teller.core.context import SEARCH_TOOLS, parse_search
from teller.core.types import Citation
from teller.knowledge.corpus import Document, passages

MARKER = re.compile(r"\[doc:([^\]\s]+)\]")
_SENTENCE_END = re.compile(r"(?<=[.!?؟])\s+|\n+")
_WORD = re.compile(r"\w+", re.UNICODE)


def markers(text: str) -> list[str]:
    """Cited document IDs in order of first appearance."""
    out: list[str] = []
    for m in MARKER.finditer(text or ""):
        if m.group(1) not in out:
            out.append(m.group(1))
    return out


def retrieved(log: list[dict[str, Any]]) -> dict[str, dict[str, str]]:
    """Documents returned by a search in this conversation: ID -> {title, content}."""
    names: dict[str, str] = {}
    for m in log:
        for tc in m.get("tool_calls") or []:
            fn = tc.get("function") or {}
            names[str(tc.get("id"))] = str(fn.get("name") or tc.get("name") or "")
    found: dict[str, dict[str, str]] = {}
    for m in log:
        if m.get("role") != "tool" or names.get(str(m.get("tool_call_id"))) not in SEARCH_TOOLS:
            continue
        for d in parse_search(str(m.get("content") or "")) or []:
            found.setdefault(d["id"], {"title": d.get("title", ""), "content": d["content"]})
    return found


def _claim(text: str, pos: int) -> str:
    """The sentence the marker at `pos` ends (markers removed)."""
    start = 0
    for m in _SENTENCE_END.finditer(text[:pos]):
        start = m.end()
    return MARKER.sub("", text[start:pos]).strip()


def _span(doc_id: str, doc: dict[str, str], claim: str) -> str:
    words = {w.lower() for w in _WORD.findall(claim) if len(w) > 2}
    ps = passages(Document(doc_id, doc.get("title", ""), doc["content"]))
    if not ps:
        return ""
    best = max(
        ps, key=lambda p: (len(words & {w.lower() for w in _WORD.findall(p.text)}), -p.start)
    )
    return f"{best.start}:{best.end}"


def reply_citations(
    text: str, log: list[dict[str, Any]]
) -> tuple[list[Citation], list[dict[str, str]]]:
    """(citations backed by a search in this conversation, problems for every other marker)."""
    got = retrieved(log)
    cites: list[Citation] = []
    problems: list[dict[str, str]] = []
    seen: set[str] = set()
    for m in MARKER.finditer(text or ""):
        doc_id = m.group(1)
        if doc_id in seen:
            continue
        seen.add(doc_id)
        if doc_id not in got:
            problems.append({"doc_id": doc_id, "problem": "not_retrieved"})
            continue
        claim = _claim(text, m.start())
        cites.append(Citation(doc_id=doc_id, span=_span(doc_id, got[doc_id], claim), claim=claim))
    return cites, problems


def searches_found_nothing(log: list[dict[str, Any]]) -> bool:
    """At least one search ran in this conversation and none returned a document."""
    ran = False
    names = {str(tc.get("id")): str((tc.get("function") or {}).get("name") or tc.get("name"))
             for m in log for tc in (m.get("tool_calls") or [])}  # fmt: skip
    for m in log:
        if m.get("role") == "tool" and names.get(str(m.get("tool_call_id"))) in SEARCH_TOOLS:
            ran = True
            content = str(m.get("content") or "").strip()
            try:
                empty = json.loads(content) == []
            except json.JSONDecodeError:
                empty = False
            if not empty and parse_search(content):
                return False
    return ran
