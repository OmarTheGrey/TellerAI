# ruff: noqa: E501
"""`make drift-test` (WP 3.6): quiet on the same mix, fires on the shifted one.

The frozen reference is sessions 1 to 160 (normal mix). The same-mix window is sessions 161 to
240; the shifted window is sessions 241 to 320. Request type and language come from the session
specs. Message length comes from the live recording run (`results/simulator/m3/sessions.jsonl`)
when it exists. Confidence has no source until the verifier (M5), so its KS test is skipped and
reported as such. Exit 0 only when the same mix is quiet and the shifted mix fires.
"""

from __future__ import annotations

import json
import sys

from simulator.sessions import ROOT, build_specs
from teller.telemetry.drift import drift_report

RUN = ROOT / "results" / "simulator" / "m3" / "sessions.jsonl"


def rows() -> list[dict[str, object]]:
    lengths: dict[str, object] = {}
    if RUN.exists():
        for line in RUN.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                lengths[r["session_id"]] = r.get("message_length")
    return [{"request_type": s.scenario, "language": s.language,
             "message_length": lengths.get(s.session_id), "confidence": None} for s in build_specs()]  # fmt: skip


def main() -> int:
    data = rows()
    ref, same, shifted = data[:160], data[160:240], data[240:320]
    quiet = drift_report(ref, same)
    fires = drift_report(ref, shifted)
    src = "measured from results/simulator/m3" if RUN.exists() else "no recording run yet: skipped"
    print(f"drift-test: reference sessions 1-160; message length {src}; confidence skipped (M5)")
    print(f"  same mix (161-240): fired={quiet.fired} psi={quiet.psi} ks_p={quiet.ks_p}")
    print(
        f"  shifted (241-320):  fired={fires.fired} psi={fires.psi} ks_p={fires.ks_p} {fires.reasons}"
    )
    ok = quiet.enough_data and fires.enough_data and not quiet.fired and fires.fired
    out = ROOT / "results" / "monitoring" / "drift.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    report = {
        "reference": "sessions 1-160",
        "same_mix": {"sessions": "161-240", **quiet.to_dict()},
        "shifted": {"sessions": "241-320", **fires.to_dict()},
        "message_length_source": src,
        "pass": ok,
    }
    out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print("drift-test: " + ("pass" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
