"""Drift (WP 3.6): PSI for request type and language, KS for message length and confidence."""

from __future__ import annotations

import random

import pytest

from teller.telemetry.drift import drift_report, ks_p, psi


def test_psi_hand_worked() -> None:
    # 50/50 to 90/10: 0.4 ln(1.8) + 0.4 ln(5) = 0.2351 + 0.6438 = 0.8789
    assert psi(["a"] * 50 + ["b"] * 50, ["a"] * 90 + ["b"] * 10) == pytest.approx(0.8789, abs=1e-3)
    assert psi(["a", "b"] * 20, ["a", "b"] * 20) == pytest.approx(0.0)


def _rows(n: int, seed: int, ar: float, s3: float, mean_len: float) -> list[dict[str, object]]:
    r = random.Random(seed)
    out = []
    for _ in range(n):
        out.append({
            "request_type": "S3" if r.random() < s3 else r.choice(["S1", "S2", "S4", "S5"]),
            "language": "ar" if r.random() < ar else "en",
            "message_length": max(5, int(r.gauss(mean_len, 15))),
            "confidence": None,
        })  # fmt: skip
    return out


def test_quiet_on_same_mix() -> None:
    rep = drift_report(_rows(160, 1, 0.15, 0.2, 80), _rows(80, 2, 0.15, 0.2, 80))
    assert rep.enough_data and not rep.fired, rep.reasons


def test_fires_on_shifted_mix() -> None:
    rep = drift_report(_rows(160, 1, 0.15, 0.2, 80), _rows(80, 3, 0.5, 0.6, 120))
    assert rep.fired
    assert any("PSI" in x for x in rep.reasons)
    assert ks_p([1.0, 2.0, 3.0] * 30, [7.0, 8.0, 9.0] * 30) < 0.01


def test_not_enough_data_does_not_fire() -> None:
    rep = drift_report(_rows(160, 1, 0.15, 0.2, 80), _rows(20, 3, 0.9, 0.9, 300))
    assert not rep.fired and not rep.enough_data
    assert "not enough data" in rep.reasons[0]
