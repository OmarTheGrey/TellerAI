"""The documents the retrievers search, and the passages they are cut into.

The benchmark's 698 documents come first, in the order τ-bench loads them, so BM25 over them scores
and breaks ties exactly as the benchmark's own `KB_search` pipeline does. Documents added with
`make kb-add` follow (`knowledge/added/`). A passage is a slice of a document's content between
Markdown headings, at most `max_chars` long; its span is `(start, end)` in the content, so
`content[start:end]` is the passage and the web app can open it.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

ADDED_DIR = Path(__file__).resolve().parent / "added"
_HEADING = re.compile(r"(?m)^#{1,6} ")
_PARAGRAPH = re.compile(r"\n\s*\n")


@dataclass(frozen=True)
class Document:
    id: str
    title: str
    content: str
    source: str = "benchmark"  # benchmark | added

    @property
    def hash(self) -> str:
        return content_hash(self.title, self.content)


@dataclass(frozen=True)
class Passage:
    doc_id: str
    title: str
    start: int
    end: int
    text: str

    @property
    def key(self) -> str:
        """Identifies the passage's text, so a cached vector is reused only for the same text."""
        body = f"{self.title}\n{self.text}".encode()
        return hashlib.sha256(body).hexdigest()[:24]


def content_hash(title: str, content: str) -> str:
    body = json.dumps({"title": title, "content": content}, sort_keys=True, ensure_ascii=False)
    return "sha256:" + hashlib.sha256(body.encode("utf-8")).hexdigest()


@lru_cache(maxsize=1)
def benchmark_documents() -> tuple[Document, ...]:
    """The 698 policy documents in τ-bench's load order."""
    from tau2.domains.banking_knowledge.environment import get_knowledge_base

    kb = get_knowledge_base()
    return tuple(Document(d.id, d.title or "", d.content or "") for d in kb.documents.values())


def added_documents(folder: Path = ADDED_DIR) -> tuple[Document, ...]:
    if not folder.is_dir():
        return ()
    out = []
    for p in sorted(folder.glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        out.append(Document(str(d["id"]), str(d.get("title", "")), str(d["content"]), "added"))
    return tuple(out)


def all_documents(folder: Path = ADDED_DIR) -> tuple[Document, ...]:
    return benchmark_documents() + added_documents(folder)


def _sections(content: str) -> list[tuple[int, int]]:
    starts = sorted({0, *(m.start() for m in _HEADING.finditer(content))})
    bounds = [*starts, len(content)]
    return [(a, b) for a, b in zip(bounds, bounds[1:], strict=False) if content[a:b].strip()]


def _cut(content: str, start: int, end: int, max_chars: int) -> list[tuple[int, int]]:
    """Split [start, end) at paragraph breaks, then hard, so no piece exceeds max_chars."""
    if end - start <= max_chars:
        return [(start, end)]
    breaks = [start + m.end() for m in _PARAGRAPH.finditer(content[start:end])] + [end]
    pieces: list[tuple[int, int]] = []
    cur = prev = start
    for b in breaks:
        if b - cur > max_chars and prev > cur:
            pieces.append((cur, prev))
            cur = prev
        while b - cur > max_chars:  # one paragraph longer than a passage
            pieces.append((cur, cur + max_chars))
            cur += max_chars
        prev = b
    if cur < end:
        pieces.append((cur, end))
    return [(a, b) for a, b in pieces if content[a:b].strip()]


def _merge(spans: list[tuple[int, int]], min_chars: int, max_chars: int) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for a, b in spans:
        if out and (b - a < min_chars or out[-1][1] - out[-1][0] < min_chars):
            pa, _ = out[-1]
            if b - pa <= max_chars:
                out[-1] = (pa, b)
                continue
        out.append((a, b))
    return out


def passages(doc: Document, max_chars: int = 900, min_chars: int = 200) -> list[Passage]:
    content = doc.content
    if not content.strip():
        return []
    spans: list[tuple[int, int]] = []
    for a, b in _sections(content):
        spans.extend(_cut(content, a, b, max_chars))
    spans = _merge(spans, min_chars, max_chars)
    out = []
    for a, b in spans:
        # Trim surrounding blank space so the span opens exactly on the passage's text.
        while a < b and content[a].isspace():
            a += 1
        while b > a and content[b - 1].isspace():
            b -= 1
        out.append(Passage(doc.id, doc.title, a, b, content[a:b]))
    return out
