"""The `api` service (contracts section 17): the web host and the recorded-reply endpoint.

- `/` serves the web host (`teller.hosts.web.create_app`, default wiring: the shipped pattern
  behind the rule gate, tools through the bank server).
- `/recorded/v1/chat/completions` replays the recording sets in `simulator/recordings/`. In
  recorded mode (the default, and always with no key) the agent's model client points here, so
  `docker compose up` needs no key and spends nothing. A miss is an error, never a live call.
- Live mode only when `MODEL_MODE=live` is set explicitly for the service.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]


def build() -> Any:
    from teller.config import Settings
    from teller.hosts.web import create_app
    from teller.recorded.app import create_app as recorded_app
    from teller.recorded.store import RecordingSet
    from teller.telemetry import spans
    from teller.telemetry.setup import init_telemetry, set_defaults
    from teller.tools.catalogue import load_catalogue
    from teller.tools.schemas import SEARCH_POLICY

    # The dashboards' release and defenses labels: what this app really runs.
    set_defaults(release=Settings().single_agent()["prompt_version"], defenses=True)
    init_telemetry(None)
    spans.declare_tools([*load_catalogue(), SEARCH_POLICY])
    app = create_app()
    folder = ROOT / "simulator" / "recordings"
    sets = [RecordingSet(p, replay_only=True) for p in sorted(folder.glob("*.jsonl.gz"))]
    app.mount("/recorded", recorded_app(sets))
    return app


def main() -> None:
    import uvicorn

    os.environ.setdefault("TELLER_RECORDED_URL", "http://127.0.0.1:8000/recorded")
    uvicorn.run(
        build(), host="0.0.0.0", port=int(os.environ.get("PORT", "8000")), log_level="warning"
    )


if __name__ == "__main__":
    main()
