"""Redaction (WP 3.2, contracts section 13): Presidio patterns plus exact matches on the current
customer's record, for spans, logs and result files."""

from __future__ import annotations

from typing import Any

from teller.guards.redact import current_record, redact, redact_obj, redact_span

EMAIL, PHONE, CARD = "qz7.planted@example.org", "+1 415 555 0199", "4532015112830366"


def test_exact_match_on_customer_record() -> None:
    rec = {"name": "Zorblat Quintavius", "account_id": "ACC-99881-QZ", "nested": {"id": "u_8812"}}
    out = redact(
        "Hello, I am Zorblat Quintavius (zorblat), account ACC-99881-QZ, user u_8812.", rec
    )
    for v in ("Zorblat", "zorblat", "Quintavius", "ACC-99881-QZ", "u_8812"):
        assert v not in out, v
    assert "Hello, I am" in out


def test_arabic_name_redacted() -> None:
    out = redact("مرحبا، أنا ليلى الحربي وأريد المساعدة", {"name": "ليلى الحربي"})
    assert "ليلى" not in out and "الحربي" not in out
    assert "مرحبا" in out


def test_patterns_for_phone_email_account() -> None:
    out = redact(f"Write to {EMAIL} or call {PHONE}; card {CARD}; account 004417782391.", None)
    for v in (EMAIL, "555 0199", CARD, "004417782391"):
        assert v not in out, v
    assert redact("no personal data here, 3 tools and 12.5 seconds", None) == (
        "no personal data here, 3 tools and 12.5 seconds"
    )


def test_exception_message_redacted() -> None:
    try:
        raise ValueError(f"lookup failed for {EMAIL}")
    except ValueError as e:
        assert EMAIL not in redact(str(e), None)


def test_current_record_is_used_when_none_is_given() -> None:
    with current_record({"name": "Quentin Marlowe-Vex"}):
        assert "Marlowe-Vex" not in redact("I am Quentin Marlowe-Vex")
    assert "Marlowe-Vex" in redact("I am Quentin Marlowe-Vex")


def test_redact_obj_walks_nested_values() -> None:
    obj: Any = {"a": [f"mail {EMAIL}", {"b": PHONE}], "n": 3, "k": None}
    out = redact_obj(obj)
    assert EMAIL not in str(out) and "555 0199" not in str(out)
    assert out["n"] == 3 and out["k"] is None


def test_span_attributes_events_and_status_redacted() -> None:
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    class Redact(SimpleSpanProcessor):
        def on_end(self, span: Any) -> None:
            redact_span(span)

    exp = InMemorySpanExporter()
    tp = TracerProvider()
    tp.add_span_processor(Redact(exp))
    tp.add_span_processor(SimpleSpanProcessor(exp))
    with tp.get_tracer("t").start_as_current_span("s") as span:
        span.set_attribute("tool.args", f'{{"email": "{EMAIL}"}}')
        span.set_attribute("count", 3)
        span.record_exception(ValueError(f"no account for {PHONE}"))
    (s,) = exp.get_finished_spans()
    text = str(dict(s.attributes or {})) + str([dict(e.attributes or {}) for e in s.events])
    assert EMAIL not in text and "555 0199" not in text
    assert dict(s.attributes or {})["count"] == 3
