"""One instrument per metric in the hand-off's "Metrics" table (contracts section 13).

The OTLP to Prometheus translation adds `_total` to counters, so each counter is created without
it. Labels are the table's, plus the five every metric carries (`env`, `release`,
`experiment_arm`, `model_mode`, `defenses`). A conversation, customer, thread or trace ID is never
a label: `label_set` refuses one, and those IDs live in traces.
"""

from __future__ import annotations

import re
import threading
from typing import Any

from teller.telemetry import setup

# name in Prometheus -> (kind, the labels the table gives it)
METRICS: dict[str, tuple[str, tuple[str, ...]]] = {
    "teller_conversations_total": ("counter", ("env", "outcome", "prompt_version", "arm")),
    "teller_gate_decisions_total": ("counter", ("env", "rule_id", "verdict")),
    "teller_tool_calls_total": ("counter", ("env", "tool", "code")),
    "teller_tool_seconds": ("histogram", ("env", "tool", "code")),
    "teller_turn_seconds": ("histogram", ("env",)),
    "teller_llm_tokens_total": ("counter", ("env", "agent", "model")),
    "teller_cost_usd_total": ("counter", ("env", "agent", "model")),
    "teller_escalations_total": ("counter", ("env", "reason")),
    "teller_confidence": ("histogram", ("env",)),
    "teller_drift_psi": ("gauge", ("feature",)),
    "teller_drift_ks_p": ("gauge", ("feature",)),
    "teller_eval_score": ("gauge", ("suite", "metric", "prompt_version")),
}
COMMON = ("env", "release", "experiment_arm", "model_mode", "defenses")
ID_LABEL = re.compile(r"(?i)(conversation|customer|thread|session|user|trace|case)_?id")
_SECONDS_BUCKETS = (0.1, 0.25, 0.5, 1, 2, 5, 10, 20, 30, 45, 60, 120)

_lock = threading.Lock()
_cache: dict[int, dict[str, Any]] = {}


def _meter() -> Any:
    if setup.meter_provider is not None:
        return setup.meter_provider.get_meter("teller")
    from opentelemetry import metrics

    return metrics.get_meter("teller")


def _instruments() -> dict[str, Any]:
    m = _meter()
    key = id(m)
    with _lock:
        if key in _cache:
            return _cache[key]
        out: dict[str, Any] = {}
        for name, (kind, _) in METRICS.items():
            otel = name.removesuffix("_total") if kind == "counter" else name
            if kind == "counter":
                out[name] = m.create_counter(otel, unit="")
            elif kind == "histogram":
                buckets = None if name == "teller_confidence" else _SECONDS_BUCKETS
                try:
                    out[name] = m.create_histogram(
                        otel, unit="", explicit_bucket_boundaries_advisory=buckets
                    )
                except TypeError:  # an SDK without bucket advice
                    out[name] = m.create_histogram(otel, unit="")
            else:
                out[name] = m.create_gauge(otel, unit="")
        _cache.clear()
        _cache[key] = out
        return out


def label_set(name: str, **labels: Any) -> dict[str, str]:
    """The table's labels for `name` plus the common five; anything else is dropped."""
    _, allowed = METRICS[name]
    base = setup.common()
    out = {k: str(base[k]) for k in COMMON}
    for k in allowed:
        if k in labels and labels[k] is not None:
            out[k] = str(labels[k])
        elif k == "arm":
            out[k] = base["experiment_arm"]
    bad = [k for k in out if ID_LABEL.search(k)]
    if bad:
        raise ValueError(f"metric labels may not be IDs: {bad}")
    return out


def add(name: str, value: float = 1.0, **labels: Any) -> None:
    try:
        _instruments()[name].add(value, label_set(name, **labels))
    except ValueError:
        raise
    except Exception:  # noqa: BLE001 - a metric must never fail a turn
        pass


def observe(name: str, value: float, **labels: Any) -> None:
    try:
        inst = _instruments()[name]
        attrs = label_set(name, **labels)
        if METRICS[name][0] == "gauge":
            inst.set(value, attrs)
        else:
            inst.record(value, attrs)
    except ValueError:
        raise
    except Exception:  # noqa: BLE001
        pass
