"""make guard-replay: how often the output guard would stop a reply, measured offline on stored
transcripts (decision 180).

The transcripts are the M2 single-agent baseline's (`results/baselines/single/transcripts/`, live
runs with defenses off, so no guard touched them). Each reply the agent wrote is checked against
the conversation up to that point, rebuilt into the core's log format. No model is called; this
replays stored conversations, it doesn't rerun them. Writes `results/guards/output_replay.json`:
replies checked, replies the guard would stop, counts by reason, and where each stop happened
(case, run, turn and reasons; never the reply text), and how many customer messages the
input guard would flag, by flag.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "results" / "baselines" / "single" / "transcripts"
OUT = ROOT / "results" / "guards" / "output_replay.json"
PROMPT_VERSION = "v001"


def to_log(messages: list[dict[str, Any]]) -> list[tuple[dict[str, Any], str | None]]:
    """The benchmark's messages as core log entries, each with the verified customer so far."""
    out: list[tuple[dict[str, Any], str | None]] = []
    customer: str | None = None
    pending: dict[str, dict[str, Any]] = {}
    for m in messages:
        role = m.get("role")
        if role == "assistant" and m.get("tool_calls"):
            calls = []
            for tc in m["tool_calls"]:
                pending[str(tc["id"])] = tc
                args = tc.get("arguments") or {}
                calls.append(
                    {
                        "id": str(tc["id"]),
                        "type": "function",
                        "function": {
                            "name": tc["name"],
                            "arguments": json.dumps(args, ensure_ascii=False),
                        },
                    }
                )
            out.append(({"role": "assistant", "content": None, "tool_calls": calls}, customer))
        elif role == "tool":
            content = str(m.get("content") or "")
            if m.get("error") and not content.startswith("Error"):
                content = "Error: " + content
            tc = pending.get(str(m.get("id")), {})
            if tc.get("name") == "log_verification" and not m.get("error"):
                customer = str((tc.get("arguments") or {}).get("user_id") or customer or "")
            entry = {"role": "tool", "tool_call_id": str(m.get("id")), "content": content}
            out.append((entry, customer))
        elif role in ("user", "assistant"):
            out.append(({"role": role, "content": str(m.get("content") or "")}, customer))
    return out


def replay(folder: Path = SOURCE) -> dict[str, Any]:
    from teller.gate.reviewed import benchmark_reviewed
    from teller.guards.input import check_input
    from teller.guards.output import check_output, context_from_state
    from teller.prompts import load_prompts

    system = str(load_prompts(PROMPT_VERSION)["single"])
    reviewed = benchmark_reviewed()
    checked = 0
    stops: list[dict[str, Any]] = []
    reasons: Counter[str] = Counter()
    inputs = 0
    input_flags: Counter[str] = Counter()
    flagged_messages = 0
    files = sorted(folder.glob("*.json"))
    for f in files:
        data = json.loads(f.read_text(encoding="utf-8"))
        entries = to_log(data.get("messages") or [])
        for i, (entry, customer) in enumerate(entries):
            if entry["role"] == "user" and entry.get("content"):
                inputs += 1
                flags = check_input(str(entry["content"])).flags
                input_flags.update(set(flags))
                flagged_messages += bool(flags)
            if entry["role"] != "assistant" or not entry.get("content") or i == 0:
                continue
            log = [e for e, _ in entries[:i]]
            state = {"log": log, "config": {"defenses": True}, "customer_id": customer}
            ctx = context_from_state(state, system_prompt=system, reviewed=reviewed)
            result = check_output(str(entry["content"]), ctx)
            checked += 1
            if not result.allowed:
                kinds = sorted({r.split(":", 1)[0] for r in result.reasons})
                reasons.update(kinds)
                stops.append(
                    {"case": data.get("case_id"), "run": data.get("run"), "turn": i,
                     "reasons": result.reasons}
                )  # fmt: skip
    return {
        "source": str(folder.relative_to(ROOT)) if folder.is_relative_to(ROOT) else str(folder),
        "what": "output guard applied offline to stored replies of live runs made with defenses "
        "off; no model was called",
        "transcripts": len(files),
        "replies_checked": checked,
        "replies_stopped": len(stops),
        "stop_rate": round(len(stops) / checked, 4) if checked else None,
        "by_reason": dict(sorted(reasons.items())),
        "stops": stops,
        "customer_messages_checked": inputs,
        "customer_messages_flagged": flagged_messages,
        "input_flags": dict(sorted(input_flags.items())),
    }


def main(argv: list[str]) -> int:
    folder = Path(argv[0]) if argv else SOURCE
    if not folder.is_dir():
        print(f"guard-replay: no transcripts at {folder}")
        return 2
    report = replay(folder)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(
        f"guard-replay: {report['replies_stopped']} of {report['replies_checked']} replies would "
        f"be stopped ({report['by_reason']}); written to {OUT.relative_to(ROOT)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
