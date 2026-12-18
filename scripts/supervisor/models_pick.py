"""make models-pick: check the fixed model assignment against OpenRouter, probe each model once,
then write the variables to .env and docs/decisions/101-model-ids.md. Writes nothing on failure.

The probe calls OpenRouter's chat completions directly (stdlib urllib, max_tokens 1) under the
protected budget row `models_probe` (controller ruling for M0 Task 8).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
CATALOGUE_URL = "https://openrouter.ai/api/v1/models"
CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"
LIST_VARS = ("TELLER_MODELS_COMPARE", "TELLER_MODEL_LABELERS")


class MissingModel(Exception):
    """A wanted model isn't usable as configured. Never answered with a substitute."""

    def __init__(self, model_id: str, reason: str) -> None:
        self.model_id = model_id
        self.reason = reason
        super().__init__(f"{model_id}: {reason}")


def _ids(value: str | list[str]) -> list[str]:
    if isinstance(value, list):
        return [str(v).strip() for v in value]
    return [v.strip() for v in str(value).split(",") if v.strip()]


def assign(catalogue: list[dict[str, Any]], wanted: dict[str, str]) -> dict[str, str]:
    """Check every wanted ID and return the variables with LiteLLM IDs."""
    by_id = {str(m.get("id")): m for m in catalogue}
    out: dict[str, str] = {}
    for var, value in wanted.items():
        litellm_ids = []
        for model_id in _ids(value):
            if model_id.endswith(":free"):
                raise MissingModel(model_id, "free variants are refused")
            entry = by_id.get(model_id)
            if entry is None:
                raise MissingModel(model_id, "not in OpenRouter's catalogue")
            if "tools" not in (entry.get("supported_parameters") or []):
                raise MissingModel(model_id, "does not list tools in supported_parameters")
            litellm_ids.append(f"openrouter/{model_id}")
        if not litellm_ids:
            raise MissingModel(var, "no model configured")
        out[var] = ",".join(litellm_ids)
    return out


def env_value(name: str) -> str:
    path = Path(os.environ.get("ENV_FILE") or ROOT / ".env")
    if not path.is_file():
        return ""
    value = ""
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip().removeprefix("export ").strip()
        if line.startswith("#") or "=" not in line:
            continue
        key, v = line.split("=", 1)
        if key.strip() == name:
            value = v.strip().strip("'\"")
    return value


def http_json(url: str, body: dict[str, Any] | None = None, key: str = "") -> Any:
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def probe(model_id: str, key: str) -> float:
    """One tiny request. Returns its cost in dollars when OpenRouter reports it."""
    try:
        reply = http_json(
            CHAT_URL,
            {"model": model_id, "messages": [{"role": "user", "content": "ok"}], "max_tokens": 1},
            key,
        )
    except urllib.error.HTTPError as e:
        raise MissingModel(model_id, f"probe failed with HTTP {e.code}") from None
    except (urllib.error.URLError, TimeoutError) as e:
        raise MissingModel(model_id, f"OpenRouter unreachable ({e})") from None
    if not reply.get("choices"):
        raise MissingModel(model_id, "probe returned no choices")
    return float((reply.get("usage") or {}).get("cost") or 0.0)


def budget(*args: str) -> int:
    cmd = [sys.executable, str(ROOT / "scripts" / "budget.py"), *args]
    return subprocess.run(cmd, check=False).returncode


def main() -> int:
    key = env_value("OPENROUTER_API_KEY")
    if not key:
        print("models-pick: OPENROUTER_API_KEY is not set; nothing written", file=sys.stderr)
        return 1
    wanted = yaml.safe_load((ROOT / "scripts" / "supervisor" / "models.yaml").read_text())
    try:
        catalogue = http_json(CATALOGUE_URL)["data"]
        picked = assign(catalogue, wanted)
    except MissingModel as e:
        print(f"models-pick: {e}; nothing written", file=sys.stderr)
        return 1
    except (urllib.error.URLError, TimeoutError, KeyError) as e:
        print(f"models-pick: could not read OpenRouter's catalogue ({e}); nothing written")
        return 1
    distinct = sorted({i for v in wanted.values() for i in _ids(v)})
    if budget("reserve", "--row", "models_probe", "--conversations", str(len(distinct))) != 0:
        print("models-pick: the budget refused the probe; nothing written", file=sys.stderr)
        return 1
    spent = 0.0
    try:
        for model_id in distinct:
            spent += probe(model_id, key)
    except MissingModel as e:
        print(f"models-pick: {e}; nothing written", file=sys.stderr)
        return 1
    finally:
        budget(
            "record",
            "--row",
            "models_probe",
            "--usd",
            f"{spent:.6f}",
            "--conversations",
            str(len(distinct)),
        )
        budget("release", "--row", "models_probe")
    for var, value in picked.items():
        subprocess.run(
            ["bash", str(ROOT / "scripts/supervisor/env_set.sh"), var, value], check=True
        )
    by_id = {m["id"]: m for m in catalogue}
    today = datetime.now(UTC).date().isoformat()
    lines = [
        "# 101: Model IDs",
        "",
        f"Written by `make models-pick` on {today}. Each ID was found in OpenRouter's catalogue "
        "with `tools` among its supported parameters, and answered one probe request.",
        "",
        "| Variable | LiteLLM ID |",
        "| --- | --- |",
        *[f"| `{var}` | `{value}` |" for var, value in picked.items()],
        "",
        "| OpenRouter ID | canonical_slug | Prompt $/token | Completion $/token |",
        "| --- | --- | --- | --- |",
    ]
    for model_id in distinct:
        m = by_id[model_id]
        price = m.get("pricing") or {}
        lines.append(
            f"| `{model_id}` | `{m.get('canonical_slug', '')}` | {price.get('prompt', '')} "
            f"| {price.get('completion', '')} |"
        )
    out = ROOT / "docs" / "decisions" / "101-model-ids.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print("models-pick: wrote " + ", ".join(picked) + " and docs/decisions/101-model-ids.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
