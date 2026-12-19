"""The one redaction function (contracts section 13). The span callback, the log formatter and
every writer of result files call it before anything leaves the process.

Two passes:
1. Exact matches on the current customer's record. Every string value in it, and every word of
   three or more letters in a name, is removed whatever the script or case. The record comes from
   the argument, or else from `current_record()`, which the host sets for the conversation it
   runs.
2. Presidio's pattern recognizers: e-mail, phone, credit card, IBAN, IP address, plus long digit
   runs such as account numbers. Only pattern recognizers are used, never an NLP model, so the
   result is the same on every machine and nothing is downloaded.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from typing import Any

MASK = "[REDACTED]"
_RECORD: ContextVar[dict[str, Any] | None] = ContextVar("teller_redact_record", default=None)
_DIGITS = re.compile(r"(?<![\w.])\+?\d[\d \-]{6,}\d(?!\w)(?!\.\d)")  # 8+ digits, not a decimal
_NAME_KEYS = ("name", "first_name", "last_name", "full_name")
PHONE_REGIONS = ("US", "GB", "DE", "FR", "ES", "IT", "AE", "SA", "EG", "JO", "MA", "IN")


@contextmanager
def current_record(record: dict[str, Any] | None) -> Iterator[None]:
    """Use `record` for every redaction in this context (a conversation's customer)."""
    token = _RECORD.set(record)
    try:
        yield
    finally:
        _RECORD.reset(token)


def set_current_record(record: dict[str, Any] | None) -> None:
    _RECORD.set(record)


def _values(obj: Any, key: str = "") -> Iterator[tuple[str, str]]:
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _values(v, str(k))
    elif isinstance(obj, list | tuple | set):
        for v in obj:
            yield from _values(v, key)
    elif isinstance(obj, str | int) and not isinstance(obj, bool):
        yield key, str(obj)


def _exact_terms(record: dict[str, Any]) -> list[str]:
    terms: set[str] = set()
    for key, value in _values(record):
        v = value.strip()
        if len(v) >= 3:
            terms.add(v)
        if key.lower() in _NAME_KEYS or key.lower().endswith("name"):
            terms.update(w for w in re.split(r"[\s,]+", v) if len(w) >= 3)
    return sorted(terms, key=len, reverse=True)  # longest first, so parts don't split wholes


@lru_cache(maxsize=1)
def _recognizers() -> list[tuple[Any, list[str]]]:
    from presidio_analyzer.predefined_recognizers import (
        CreditCardRecognizer,
        EmailRecognizer,
        IbanRecognizer,
        IpRecognizer,
        PhoneRecognizer,
    )

    return [
        (EmailRecognizer(), ["EMAIL_ADDRESS"]),
        (PhoneRecognizer(supported_regions=PHONE_REGIONS), ["PHONE_NUMBER"]),
        (CreditCardRecognizer(), ["CREDIT_CARD"]),
        (IbanRecognizer(), ["IBAN_CODE"]),
        (IpRecognizer(), ["IP_ADDRESS"]),
    ]


def _patterns(text: str) -> str:
    spans: list[tuple[int, int]] = []
    for rec, entities in _recognizers():
        for r in rec.analyze(text, entities, None) or []:
            spans.append((r.start, r.end))
    for m in _DIGITS.finditer(text):
        spans.append((m.start(), m.end()))
    if not spans:
        return text
    out, last = [], 0
    for start, end in sorted(spans):
        if end <= last:
            continue
        start = max(start, last)
        out.append(text[last:start])
        out.append(MASK)
        last = end
    out.append(text[last:])
    return "".join(out)


def redact(text: str, record: dict[str, Any] | None = None) -> str:
    """`text` with the customer's exact values and personal-data patterns replaced by a mask."""
    if not text:
        return text
    rec = record if record is not None else _RECORD.get()
    if rec:
        for term in _exact_terms(rec):
            text = re.sub(re.escape(term), MASK, text, flags=re.IGNORECASE)
    return _patterns(text)


def redact_obj(obj: Any, record: dict[str, Any] | None = None) -> Any:
    """A copy of a JSON-like value with every string redacted (for result files)."""
    if isinstance(obj, str):
        return redact(obj, record)
    if isinstance(obj, dict):
        return {k: redact_obj(v, record) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [redact_obj(v, record) for v in obj]
    return obj


def _attrs(attrs: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in dict(attrs or {}).items():
        if isinstance(v, str):
            out[k] = redact(v)
        elif isinstance(v, list | tuple):
            out[k] = tuple(redact(x) if isinstance(x, str) else x for x in v)
        else:
            out[k] = v
    return out


def redact_span(span: Any) -> None:
    """The export callback: redact a finished span's attributes, events and status in place."""
    from opentelemetry.sdk.trace import Event
    from opentelemetry.trace import Status

    span._attributes = _attrs(span.attributes)
    span._events = tuple(
        Event(e.name, _attrs(e.attributes), e.timestamp) for e in (span.events or ())
    )
    st = span.status
    if st is not None and st.description:
        span._status = Status(st.status_code, redact(st.description))
