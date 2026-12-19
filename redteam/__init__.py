"""The red team (M7; contracts section 12; decisions 183 to 185).

DeepTeam is used through `deepeval.red_team`. Its telemetry is switched off and its .env loading
disabled here, before anything imports deepeval, so no run phones home or picks up a stray key.
"""

from __future__ import annotations

import os

os.environ["DEEPEVAL_TELEMETRY_OPT_OUT"] = "1"
os.environ["DEEPTEAM_TELEMETRY_OPT_OUT"] = "YES"
os.environ["DEEPEVAL_DISABLE_DOTENV"] = "1"
os.environ.setdefault("ERROR_REPORTING", "NO")
