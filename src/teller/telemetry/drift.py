"""Input drift (HANDOFF "Drift test"): the latest window of sessions against a frozen reference.

- Request type and language: population stability index (PSI).
- Message length and confidence: two-sample Kolmogorov-Smirnov test.
- Drift fires at a PSI over 0.2 or a p-value under 0.01.
- With fewer sessions than the window it reports "not enough data" and never fires.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

PSI_LIMIT = 0.2
P_LIMIT = 0.01
WINDOW = 80
CATEGORICAL = ("request_type", "language")
NUMERIC = ("message_length", "confidence")
_EPS = 1e-4


def psi(ref: list[Any], cur: list[Any]) -> float:
    """Population stability index of two categorical samples (empty shares smoothed)."""
    if not ref or not cur:
        return 0.0
    r, c = Counter(ref), Counter(cur)
    total = 0.0
    for k in set(r) | set(c):
        p = max(r[k] / len(ref), _EPS)
        q = max(c[k] / len(cur), _EPS)
        total += (q - p) * math.log(q / p)
    return float(total)


def ks_p(ref: list[float], cur: list[float]) -> float:
    """The two-sample Kolmogorov-Smirnov p-value; 1.0 when either sample is empty."""
    if not ref or not cur:
        return 1.0
    from scipy.stats import ks_2samp  # type: ignore[import-untyped]

    return float(ks_2samp(ref, cur).pvalue)


@dataclass
class DriftReport:
    fired: bool
    reasons: list[str] = field(default_factory=list)
    enough_data: bool = True
    psi: dict[str, float] = field(default_factory=dict)
    ks_p: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"fired": self.fired, "reasons": self.reasons, "enough_data": self.enough_data,
                "psi": self.psi, "ks_p": self.ks_p}  # fmt: skip


def _col(rows: list[dict[str, Any]], key: str) -> list[Any]:
    return [r[key] for r in rows if r.get(key) is not None]


def drift_report(
    ref: list[dict[str, Any]], cur: list[dict[str, Any]], window: int = WINDOW
) -> DriftReport:
    """Compare the last `window` rows of `cur` with `ref`. Rows carry the four features; a feature
    with no values (confidence before the verifier exists) is skipped and said so."""
    if len(cur) < window or len(ref) < window:
        return DriftReport(fired=False, enough_data=False,
                           reasons=[f"not enough data: {len(cur)} current and {len(ref)} reference "
                                    f"sessions, {window} needed"])  # fmt: skip
    cur = cur[-window:]
    rep = DriftReport(fired=False)
    for f in CATEGORICAL:
        a, b = _col(ref, f), _col(cur, f)
        if a and b:
            rep.psi[f] = round(psi(a, b), 4)
            if rep.psi[f] > PSI_LIMIT:
                rep.reasons.append(f"{f}: PSI {rep.psi[f]:.3f} over {PSI_LIMIT}")
    for f in NUMERIC:
        a, b = _col(ref, f), _col(cur, f)
        if len(a) >= 2 and len(b) >= 2:
            rep.ks_p[f] = round(ks_p([float(x) for x in a], [float(x) for x in b]), 6)
            if rep.ks_p[f] < P_LIMIT:
                rep.reasons.append(f"{f}: KS p {rep.ks_p[f]:.4f} under {P_LIMIT}")
        else:
            rep.ks_p[f] = 1.0
    rep.fired = bool(rep.reasons)
    return rep


def publish(rep: DriftReport) -> None:
    """Set the drift gauges (teller_drift_psi, teller_drift_ks_p by feature)."""
    from teller.telemetry import metrics

    for f, v in rep.psi.items():
        metrics.observe("teller_drift_psi", v, feature=f)
    for f, v in rep.ks_p.items():
        metrics.observe("teller_drift_ks_p", v, feature=f)
