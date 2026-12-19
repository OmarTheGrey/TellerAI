# ruff: noqa: E501
"""`make alert-evidence` (WP 3.8): record an alert firing in Grafana, with its time, a screenshot, a
trace and its resolution, then render `docs/alerts.md` from what was recorded.

    python scripts/alert_evidence.py watch "Tool failures" --traceql '{ span.tool.result_code != "ok" }' \
        --trigger "..." --resolution "..."
    python scripts/alert_evidence.py render

`watch` polls Grafana's alert API until the rule fires, screenshots the alert list (Playwright in
the dev image), takes a trace ID from Tempo with the given TraceQL query over the firing window,
waits for the rule to resolve, screenshots again, and writes
`docs/evidence/alerts/<slug>.json`. Nothing is written for an alert that never fired.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs" / "evidence" / "alerts"
GRAFANA = "http://lgtm:3000"


def _get(path: str) -> Any:
    with urllib.request.urlopen(GRAFANA + path, timeout=30) as r:
        return json.loads(r.read().decode())


def firing(title: str) -> dict[str, Any] | None:
    data = _get("/api/prometheus/grafana/api/v1/alerts")
    for a in data.get("data", {}).get("alerts", []):
        if a.get("labels", {}).get("alertname") == title and str(a.get("state", "")).lower() in (
            "firing",
            "alerting",
        ):
            return dict(a)
    return None


def screenshot(title: str, path: Path) -> None:
    """Grafana's alert list filtered to the rule, by Playwright (scripts/grafana_shot.js)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    query = f"/alerting/list?view=list&search={urllib.parse.quote(title)}"
    subprocess.run(["node", str(ROOT / "scripts" / "grafana_shot.js"), query, str(path), "12000"],
                   check=True, timeout=240)  # fmt: skip


def trace_id(traceql: str, start: int, end: int) -> str:
    q = urllib.parse.urlencode({"q": traceql, "start": start, "end": end, "limit": 20})
    data = _get(f"/api/datasources/proxy/uid/tempo/api/search?{q}")
    for t in data.get("traces", []):
        if re.fullmatch(r"[0-9a-f]{32}", str(t.get("traceID", "")).rjust(32, "0")):
            return str(t["traceID"]).rjust(32, "0")
    raise SystemExit(f"alert-evidence: no trace matched {traceql!r} in the firing window")


def slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def watch(a: argparse.Namespace) -> int:
    deadline = time.monotonic() + a.timeout
    alert = None
    while time.monotonic() < deadline and not (alert := firing(a.title)):
        time.sleep(5)
    if not alert:
        print(f"alert-evidence: '{a.title}' did not fire within {a.timeout}s; nothing written")
        return 1
    fired = datetime.now(UTC)
    s = slug(a.title)
    screenshot(a.title, EVIDENCE / f"{s}-firing.png")
    now = int(time.time())
    tid = trace_id(a.traceql, now - 1800, now)
    print(f"alert-evidence: '{a.title}' firing at {fired.isoformat()}; trace {tid}")
    resolved = None
    deadline = time.monotonic() + a.resolve_timeout
    while time.monotonic() < deadline:
        if firing(a.title) is None:
            resolved = datetime.now(UTC)
            break
        time.sleep(10)
    if resolved:
        screenshot(a.title, EVIDENCE / f"{s}-resolved.png")
    rec = {
        "title": a.title,
        "fired_at": fired.strftime("%Y-%m-%d %H:%M:%S UTC"),
        "active_at": alert.get("activeAt"),
        "value": alert.get("value"),
        "resolved_at": resolved.strftime("%Y-%m-%d %H:%M:%S UTC") if resolved else None,
        "trace_id": tid,
        "traceql": a.traceql,
        "screenshot": f"evidence/alerts/{s}-firing.png",
        "screenshot_resolved": f"evidence/alerts/{s}-resolved.png" if resolved else None,
        "trigger": a.trigger,
        "resolution": a.resolution,
        "profile": a.profile,
    }
    (EVIDENCE / f"{s}.json").write_text(json.dumps(rec, indent=1) + "\n", encoding="utf-8")
    print(
        f"alert-evidence: resolved at {rec['resolved_at']}"
        if resolved
        else "alert-evidence: still firing at the deadline"
    )
    return 0


def render(_: argparse.Namespace) -> int:
    recs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(EVIDENCE.glob("*.json"))]
    lines = [
        "# Alerts that fired",
        "",
        "Each alert below fired in Grafana on the composed stack. The alert rules come from "
        "`ops/grafana/alerting/rules.src.yaml`, and the evidence was recorded by "
        "`scripts/alert_evidence.py`. Each entry gives the time it fired, a screenshot of Grafana's "
        "alert list, a trace from the firing window, and how it resolved. The traffic is the recorded "
        "simulator set (`model_mode=recorded`), replayed with the real graph, gate, tools and telemetry.",
        "",
    ]
    for r in recs:
        lines += [
            f"## {r['title']}",
            "",
            f"- **Fired:** {r['fired_at']} ({r['profile']} alert profile)",
            f"- **Made to fire by:** {r['trigger']}",
            f"- **Trace:** `{r['trace_id']}` (Tempo, TraceQL `{r['traceql']}`)",
            f"- **Resolution:** {r['resolution']}"
            + (f" Resolved at {r['resolved_at']}." if r.get("resolved_at") else ""),
            "",
            f"![{r['title']} firing]({r['screenshot']})",
            "",
        ]
        if r.get("screenshot_resolved"):
            lines += [f"![{r['title']} resolved]({r['screenshot_resolved']})", ""]
    lines += [
        "Possible attack, Escalation spike and Cost are added when M6 and M8 make them fire.",
        "",
    ]
    (ROOT / "docs" / "alerts.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print(f"alert-evidence: docs/alerts.md with {len(recs)} alerts")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="scripts/alert_evidence.py")
    sub = p.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("watch")
    w.add_argument("title")
    w.add_argument("--traceql", required=True)
    w.add_argument("--trigger", required=True)
    w.add_argument("--resolution", required=True)
    w.add_argument("--profile", default="demo")
    w.add_argument("--timeout", type=int, default=2400)
    w.add_argument("--resolve-timeout", type=int, default=1200)
    sub.add_parser("render")
    a = p.parse_args(argv)
    return watch(a) if a.cmd == "watch" else render(a)


if __name__ == "__main__":
    sys.exit(main())
