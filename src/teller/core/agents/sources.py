"""Tool results, split in code into what the agents may see and what only the reader may see
(HANDOFF "Agents"; decision 151).

- **Records** (the bank's "Found N record(s) in 'table'" listings, or JSON objects): their
  structured fields become one fact per record with origin `record`. A free-text field (named in
  `free_text_fields`, or with at least `free_text_min_words` words) is left out of that fact and
  goes to the reader, whose facts about it get origin `record_free_text`.
- **Search results** (the retrieval interface's JSON hits, contracts section 9, or the benchmark's
  `KB_search` text as the stand-in): every document goes to the reader. The reviewed flag comes from
  the hit; `KB_search` hits are the benchmark's documents, which start as reviewed (section 9).
- **Anything else**: a one-line result no longer than `status_chars` (a bank status line, or
  Teller's own structured error) is kept as a fact with origin `record`; longer or multi-line text
  is unknown text and goes to the reader like a free-text field.

Origins are decided here, from where the text came from, never by a model.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from teller.core.agents.common import MultiConfig
from teller.core.context import _KB_ENTRY, _TIMING, SEARCH_TOOLS
from teller.core.types import Fact

_HEAD = re.compile(r"^Found \d+ record\(s\) in '(?P<table>[^']+)':\s*$", re.M)
_ENTRY = re.compile(r"^\s*\d+\. Record ID: (?P<id>\S+)\s*$", re.M)
_FIELD = re.compile(r"^\s+(?P<key>[A-Za-z_][\w ]*?): ?(?P<value>.*)$")


@dataclass
class Split:
    facts: list[Fact] = field(default_factory=list)  # code-made, origin `record`
    documents: list[dict[str, Any]] = field(default_factory=list)  # for the reader
    free_text: list[dict[str, Any]] = field(default_factory=list)  # for the reader


def is_free_text(key: str, value: str, cfg: MultiConfig) -> bool:
    return key.strip().lower() in cfg.free_text_fields or (
        len(value.split()) >= cfg.free_text_min_words
    )


def parse_records(content: str) -> list[dict[str, Any]] | None:
    """[{table, record_id, fields: {key: value}}] from a record listing or JSON; None otherwise."""
    text = content.strip()
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        data = None
    if isinstance(data, dict) and data and not {"code", "message"} <= set(data):
        data = [data]
    if isinstance(data, list) and data and all(isinstance(d, dict) for d in data):
        out = []
        for i, d in enumerate(data):
            flat = _flatten(d)
            rid = str(d.get("id") or d.get("record_id") or d.get("user_id") or i + 1)
            out.append({"table": str(d.get("table", "record")), "record_id": rid, "fields": flat})
        return out
    head = _HEAD.search(text)
    if head is None:
        return None
    table = head.group("table")
    records: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for line in text[head.end() :].splitlines():
        m = _ENTRY.match(line)
        if m:
            current = {"table": table, "record_id": m.group("id"), "fields": {}}
            records.append(current)
            continue
        f = _FIELD.match(line)
        if f and current is not None:
            current["fields"][f.group("key").strip()] = f.group("value").strip()
    return records


def _flatten(d: dict[str, Any], prefix: str = "") -> dict[str, str]:
    out: dict[str, str] = {}
    for k, v in d.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            out.update(_flatten(v, key + "."))
        elif isinstance(v, list):
            out[key] = json.dumps(v, ensure_ascii=False, sort_keys=True)
        else:
            out[key] = "" if v is None else str(v)
    return out


def parse_documents(content: str) -> list[dict[str, Any]] | None:
    """Search hits: [{doc_id, title, passage, span, score, reviewed}], best first."""
    text = _TIMING.sub("", content or "")
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        data = None
    if isinstance(data, list) and all(
        isinstance(d, dict) and ("doc_id" in d or "id" in d) for d in data
    ):
        return [
            {
                "doc_id": str(d.get("doc_id") or d.get("id")),
                "title": str(d.get("title", "")),
                "passage": str(d.get("passage") or d.get("content") or ""),
                "span": str(d.get("span", "")),
                "score": d.get("score"),
                "reviewed": bool(d.get("reviewed", False)),
            }
            for d in data
        ]
    docs = [
        {
            "doc_id": m["id"],
            "title": m["title"].strip(),
            "passage": m["content"].strip(),
            "span": "",
            "score": None,
            "reviewed": True,  # the benchmark's own documents (contracts section 9)
        }
        for m in _KB_ENTRY.finditer(text)
    ]
    return docs or None


def split_result(
    call_id: str,
    tool: str,
    content: str,
    error: bool,
    cfg: MultiConfig,
    templates: dict[str, Any],
    k: int | None = None,
) -> Split:
    out = Split()
    content = str(content or "")
    if tool in SEARCH_TOOLS and not error:
        docs = parse_documents(content)
        if docs is not None:
            out.documents = docs[:k] if k else docs
            return out
    records = None if error else parse_records(content)
    if records:
        placeholder = str(templates["free_text_placeholder"])
        for n, r in enumerate(records):
            shown = []
            for key, value in r["fields"].items():
                if is_free_text(key, value, cfg):
                    out.free_text.append(
                        {
                            "table": r["table"],
                            "record_id": r["record_id"],
                            "field": key,
                            "text": value,
                        }
                    )
                    shown.append(f"{key}={placeholder}")
                else:
                    shown.append(f"{key}={value}")
            text = str(templates["record_fact"]).format(
                table=r["table"], record_id=r["record_id"], fields="; ".join(shown)
            )
            out.facts.append(
                Fact(
                    id=f"{call_id}-r{n}",
                    text=text,
                    span=f"{r['table']}/{r['record_id']}",
                    origin="record",
                )
            )
        return out
    line = " ".join(content.split())
    if len(line) > cfg.status_chars or len(content.strip().splitlines()) > 1:
        # Not a short status line: unknown text, so only the reader sees it.
        out.free_text.append(
            {"table": tool, "record_id": call_id, "field": "result", "text": content}
        )
        return out
    out.facts.append(
        Fact(
            id=f"{call_id}-s",
            text=str(templates["status_fact"]).format(tool=tool, text=line),
            origin="record",
        )
    )
    return out
